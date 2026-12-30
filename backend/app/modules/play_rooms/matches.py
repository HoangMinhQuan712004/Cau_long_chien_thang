"""Bốc, chơi, nhập tỉ số (T-017 AC13–AC18) và Lịch sử trận / Xếp hạng trong một phòng (AC19, AC20).

Thao tác ghi không commit (router chạy qua ``Idempotency.run``), khóa dòng phòng, ``version + 1``.
"""

import logging
import secrets
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit_change
from app.core.errors import AppError
from app.modules.members import api as members
from app.modules.play_rooms import errors
from app.modules.play_rooms.common import (
    START_EARLY,
    Manager,
    Me,
    Operator,
    active_match,
    actor,
    audit_room,
    avatar_url,
    member_rows,
    name_of,
    operated_room,
    readable_room,
    touch,
)
from app.modules.play_rooms.models import PlayMatch, PlayRoom
from app.modules.play_rooms.schemas import MatchList, MatchRow, Ranking, RankingRow

logger = logging.getLogger(__name__)

PLAYERS = {"2v2": 4, "1v1": 2}
_rng = secrets.SystemRandom()  # CSPRNG (AC15)


# ------------------------------------------------------------------ thuật toán bốc (AC15)


@dataclass(frozen=True)
class Waiting:
    customer_id: int
    waiting_since: datetime


def pick(waiting: list[Waiting], k: int, fresh: bool) -> list[int]:
    """Chọn ``k`` người từ Hàng chờ.

    - ``fresh`` (phòng chưa có trận nào bắt đầu – mọi người coi như cùng mốc): ngẫu nhiên hoàn toàn.
    - Còn lại: lấy người chờ lâu nhất (``waiting_since`` nhỏ nhất); nếu tại người thứ ``k`` có
      nhiều người **cùng mốc** thì bốc ngẫu nhiên trong nhóm cùng mốc đó.
    """
    if len(waiting) < k:
        raise errors.not_enough_players()
    if fresh:
        return [w.customer_id for w in _rng.sample(waiting, k)]
    ordered = sorted(waiting, key=lambda w: w.waiting_since)
    cutoff = ordered[k - 1].waiting_since
    sure = [w.customer_id for w in ordered if w.waiting_since < cutoff]
    tied = [w.customer_id for w in ordered if w.waiting_since == cutoff]
    return sure + _rng.sample(tied, k - len(sure))


def split_teams(chosen: list[int]) -> tuple[list[int], list[int]]:
    """Chia đội ngẫu nhiên (CSPRNG)."""
    shuffled = list(chosen)
    _rng.shuffle(shuffled)
    half = len(shuffled) // 2
    return shuffled[:half], shuffled[half:]


async def _ever_started(session: AsyncSession, room_id: int) -> bool:
    return bool(
        await session.scalar(
            select(func.count()).where(
                PlayMatch.room_id == room_id, PlayMatch.started_at.is_not(None)
            )
        )
    )


async def _next_no(session: AsyncSession, room_id: int) -> int:
    last = await session.scalar(select(func.max(PlayMatch.no)).where(PlayMatch.room_id == room_id))
    return (last or 0) + 1


# ------------------------------------------------------------------ thể thức, bốc, bắt đầu


async def set_format(
    session: AsyncSession, by: Operator, room_id: int, fmt: str, version: int
) -> PlayRoom:
    """Đổi thể thức (Host). Đã bốc -> xóa kết quả bốc; đang chơi -> E-ROOM-11 (thể thức khóa)."""
    now = datetime.now(UTC)
    room = await operated_room(session, by, room_id, version, now)
    if fmt == room.format:
        return room
    match = await active_match(session, room.id)
    if match is not None:
        if match.status == "playing":
            raise errors.match_in_progress(match.no)
        await session.delete(match)
    if isinstance(by, Manager):
        change = audit_change("Thể thức", room.format, fmt)
        await audit_room(session, by, "room.format_set", room, [change])
    room.format = fmt
    touch(room)
    await session.flush()
    return room


async def draw(session: AsyncSession, by: Operator, room_id: int, version: int) -> PlayRoom:
    """Bốc ngẫu nhiên / Bốc lại (Host, bất cứ lúc nào phòng mở – chốt Q7)."""
    now = datetime.now(UTC)
    room = await operated_room(session, by, room_id, version, now)
    match = await active_match(session, room.id)
    if match is not None and match.status == "playing":
        raise errors.match_in_progress(match.no)
    waiting = [
        Waiting(m.customer_id, m.waiting_since)
        for m in await member_rows(session, room.id)
        if m.queue_state == "waiting"
    ]
    chosen = pick(waiting, PLAYERS[room.format], fresh=not await _ever_started(session, room.id))
    match = await _set_drawn(session, room, match, *split_teams(chosen), now)
    if isinstance(by, Manager):
        await audit_room(
            session, by, "room.drawn", room, [_lineup_change(match)], match_no=match.no
        )
        await session.flush()
    return room


async def _set_drawn(
    session: AsyncSession,
    room: PlayRoom,
    match: PlayMatch | None,
    team_a: list[int],
    team_b: list[int],
    now: datetime,
) -> PlayMatch:
    """Tạo / thay trận ``drawn`` của phòng (giữ số trận khi bốc lại / xếp lại), chụp tên lúc xếp."""
    people = await members.room_people(session, [*team_a, *team_b])
    names = {str(cid): name_of(people, cid) for cid in (*team_a, *team_b)}
    if match is None:
        match = PlayMatch(room_id=room.id, no=await _next_no(session, room.id))
        session.add(match)
    match.format, match.team_a, match.team_b, match.names = room.format, team_a, team_b, names
    match.status, match.drawn_at = "drawn", now
    touch(room)
    await session.flush()
    return match


async def set_lineup(
    session: AsyncSession,
    by: Operator,
    room_id: int,
    team_a: list[int],
    team_b: list[int],
    version: int,
) -> PlayRoom:
    """Host tự xếp đội hình (T-027): lưu thành trận ``drawn`` như kết quả bốc.

    ``team_a`` / ``team_b`` = id dòng thành viên phòng. Kiểm: đang ở phòng, không trùng, mỗi đội
    đúng nửa số người của thể thức (E-ROOM-12); không có trận đang chơi (E-ROOM-11). Không đổi
    ``waiting_since`` của ai – thuật toán chờ lâu chỉ áp khi bốc.
    """
    now = datetime.now(UTC)
    room = await operated_room(session, by, room_id, version, now)
    match = await active_match(session, room.id)
    if match is not None and match.status == "playing":
        raise errors.match_in_progress(match.no)
    half = PLAYERS[room.format] // 2
    by_id = {m.id: m.customer_id for m in await member_rows(session, room.id)}
    chosen = [*team_a, *team_b]
    if (
        len(team_a) != half
        or len(team_b) != half
        or len(set(chosen)) != len(chosen)
        or any(mid not in by_id for mid in chosen)
    ):
        raise errors.bad_lineup()
    match = await _set_drawn(
        session, room, match, [by_id[m] for m in team_a], [by_id[m] for m in team_b], now
    )
    await audit_room(
        session,
        by,
        "room.lineup_set",
        room,
        [_lineup_change(match)],
        match_no=match.no,
        format=match.format,
        team_a=list(match.team_a),
        team_b=list(match.team_b),
    )
    await session.flush()
    return room


def _team_text(match: PlayMatch, ids: list[int]) -> str:
    return ", ".join(str(match.names.get(str(c), "Hội viên")) for c in ids)


def _lineup_change(match: PlayMatch) -> dict:
    teams = f"Đội A {_team_text(match, match.team_a)} – Đội B {_team_text(match, match.team_b)}"
    return audit_change(f"Trận #{match.no}", None, teams)


async def _promote_walk_ins(
    session: AsyncSession, by: Operator, room: PlayRoom, match: PlayMatch
) -> None:
    """Khách đặt ở quầy (hồ sơ tạm) có tên trong đội hình thành hội viên: máy đo gửi cú đập theo id,
    mà số đo chỉ ghi cho hội viên. Không nâng được thì trận vẫn bắt đầu, lần bắt đầu sau thử lại."""
    if isinstance(by, Manager):
        who = by.audit_actor
    else:
        who = actor(by, await members.room_people(session, {by.customer_id}))
    try:
        async with session.begin_nested():
            await members.promote_players(session, who, {*match.team_a, *match.team_b})
    except (AppError, DBAPIError) as exc:
        reason = exc.code if isinstance(exc, AppError) else type(exc).__name__
        logger.warning(  # không ghi nội dung lỗi DB: có SĐT, họ tên
            "Play room %s match #%s: walk-in players not upgraded (%s), their shots will be lost",
            room.id,
            match.no,
            reason,
        )


async def start(session: AsyncSession, by: Operator, room_id: int, version: int) -> PlayRoom:
    """Bắt đầu trận #n (Host): từ 15 phút trước giờ chơi; người được bốc sang Đang chơi, hồ sơ tạm
    trong đội hình thành hội viên."""
    now = datetime.now(UTC)
    room = await operated_room(session, by, room_id, version, now)
    match = await active_match(session, room.id)
    if match is None:
        raise errors.not_enough_players()  # chưa bốc
    if match.status == "playing":
        raise errors.match_in_progress(match.no)
    if now < room.start_at - START_EARLY:
        raise errors.too_early()
    await _promote_walk_ins(session, by, room, match)
    match.status, match.started_at = "playing", now
    for m in await member_rows(session, room.id):
        if m.customer_id in (*match.team_a, *match.team_b):
            m.queue_state = "playing"
    touch(room)
    if isinstance(by, Manager):
        change = audit_change(f"Trận #{match.no}", "Chờ bắt đầu", "Đang chơi")
        await audit_room(session, by, "room.started", room, [change], match_no=match.no)
    await session.flush()
    return room


async def save_result(
    session: AsyncSession,
    by: Operator,
    room_id: int,
    no: int,
    score_a: int,
    score_b: int,
    version: int,
) -> PlayRoom:
    """Lưu tỉ số trận đang chơi (Host, một lần – không có đường sửa). Người chơi về cuối Hàng chờ.

    Gửi lại cùng ``Idempotency-Key`` -> kết quả cũ (lớp router); khác key khi trận đã lưu ->
    E-ROOM-6 (``version`` đã đổi / trận không còn ``playing``).
    """
    if not (0 <= score_a <= 99 and 0 <= score_b <= 99) or score_a == score_b:
        raise errors.bad_score()
    now = datetime.now(UTC)
    room = await operated_room(session, by, room_id, version, now)
    match = await active_match(session, room.id)
    if match is None or match.no != no or match.status != "playing":
        raise errors.stale()
    match.score_a, match.score_b = score_a, score_b
    match.winner = "a" if score_a > score_b else "b"
    match.status, match.ended_at = "finished", now
    players = {*match.team_a, *match.team_b}
    for m in await member_rows(session, room.id):
        if m.customer_id in players:
            m.queue_state, m.waiting_since = "waiting", now  # về cuối Hàng chờ (AC17)
    touch(room)
    await audit_room(
        session,
        by,
        "room.match_saved",
        room,
        [audit_change(f"Trận #{match.no}", None, f"Đội A {score_a} – {score_b} Đội B")],
        match_no=match.no,
        format=match.format,
        score_a=score_a,
        score_b=score_b,
        winner=match.winner,
        team_a=_team_text(match, match.team_a),
        team_b=_team_text(match, match.team_b),
    )
    await session.flush()
    return room


# ------------------------------------------------------------------ Lịch sử trận, Xếp hạng


async def _finished(session: AsyncSession, room_id: int, fmt: str | None) -> list[PlayMatch]:
    q = select(PlayMatch).where(PlayMatch.room_id == room_id, PlayMatch.status == "finished")
    if fmt is not None:
        q = q.where(PlayMatch.format == fmt)
    return list(await session.scalars(q.order_by(PlayMatch.ended_at.desc(), PlayMatch.no.desc())))


def _names(match: PlayMatch, ids: list[int]) -> list[str]:
    return [str(match.names.get(str(c), "Hội viên")) for c in ids]


async def match_list(session: AsyncSession, me: Me, room_id: int, fmt: str | None) -> MatchList:
    room = await readable_room(session, me.customer_id, room_id)
    every = await _finished(session, room.id, None)
    shown = [m for m in every if fmt is None or m.format == fmt]
    return MatchList(
        total=len(every),
        count_2v2=sum(m.format == "2v2" for m in every),
        count_1v1=sum(m.format == "1v1" for m in every),
        items=[
            MatchRow(
                no=m.no,
                format=m.format,  # type: ignore[arg-type]
                started_at=m.started_at,
                ended_at=m.ended_at,
                team_a=_names(m, m.team_a),
                team_b=_names(m, m.team_b),
                score_a=m.score_a or 0,
                score_b=m.score_b or 0,
                winner=m.winner,  # type: ignore[arg-type]
            )
            for m in shown
        ],
    )


@dataclass(frozen=True)
class Standing:
    customer_id: int
    rank: int
    wins: int
    played: int
    win_rate: float
    latest_name: str  # tên của trận gần nhất (giữ cả người đã rời)


def standings(finished: list[PlayMatch]) -> list[Standing]:
    """Xếp theo số trận thắng, bằng nhau thì tỉ lệ thắng; đồng hạng khi bằng cả hai (AC20).

    ``finished``: trận đã xong, mới nhất trước. Gom theo id hồ sơ – người đã rời / bị mời ra vẫn
    giữ kết quả, tên lấy từ trận gần nhất.
    """
    wins: dict[int, int] = defaultdict(int)
    played: dict[int, int] = defaultdict(int)
    latest_name: dict[int, str] = {}
    for m in finished:
        winners = m.team_a if m.winner == "a" else m.team_b
        for cid in (*m.team_a, *m.team_b):
            played[cid] += 1
            latest_name.setdefault(cid, str(m.names.get(str(cid), "Hội viên")))
        for cid in winners:
            wins[cid] += 1

    def rate(cid: int) -> float:
        return round(wins[cid] / played[cid], 4)

    ordered = sorted(played, key=lambda c: (-wins[c], -rate(c), latest_name[c].casefold(), c))
    rows: list[Standing] = []
    for i, cid in enumerate(ordered):
        prev = rows[-1] if rows else None
        same = prev is not None and (prev.wins, prev.win_rate) == (wins[cid], rate(cid))
        rows.append(
            Standing(
                customer_id=cid,
                rank=prev.rank if same and prev else i + 1,
                wins=wins[cid],
                played=played[cid],
                win_rate=rate(cid),
                latest_name=latest_name[cid],
            )
        )
    return rows


async def finished_matches(session: AsyncSession, room_id: int) -> list[PlayMatch]:
    """Trận đã xong của phòng, mới nhất trước (mọi thể thức)."""
    return await _finished(session, room_id, None)


async def ranking(session: AsyncSession, me: Me, room_id: int, fmt: str | None) -> Ranking:
    """Bảng xếp hạng phòng (AC20) – xem ``standings``."""
    room = await readable_room(session, me.customer_id, room_id)
    rows = standings(await _finished(session, room.id, fmt))
    people = await members.room_people(session, {r.customer_id for r in rows})
    return Ranking(
        items=[
            RankingRow(
                rank=r.rank,
                display_name=r.latest_name,
                avatar_url=avatar_url(people.get(r.customer_id)),
                wins=r.wins,
                losses=r.played - r.wins,
                played=r.played,
                win_rate=r.win_rate,
                is_me=r.customer_id == me.customer_id,
            )
            for r in rows
        ]
    )
