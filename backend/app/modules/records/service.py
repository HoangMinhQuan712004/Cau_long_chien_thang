"""Bảng xếp hạng tốc độ + kỷ lục cá nhân (T-030 giai đoạn A). Chỉ đọc.

T-047: mọi truy vấn ở đây chỉ lấy số đo **đã duyệt** (``APPROVED``) – bản chờ duyệt / bị từ chối
không tính hạng, kỷ lục hay video. Từ 25/11 ``APPROVED`` còn lọc **nguồn máy đo** (camera AI).
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.modules.auth import api as auth
from app.modules.booking_engine import api as engine
from app.modules.members import api as members
from app.modules.play_rooms import api as rooms
from app.modules.records import tv_link, video
from app.modules.records.models import SpeedRecord
from app.modules.records.schemas import (
    LiveRecord,
    LiveRecordBreak,
    Period,
    PlayStats,
    RecordBreakItem,
    RecordBreakList,
    RecordVideoCard,
    RecordVideoList,
    SpeedMe,
    SpeedRanking,
    SpeedRankingRow,
    VideoPeriod,
)

TOP = 10
TV_RECENT = timedelta(hours=24)  # cú vừa đo: màn chúc mừng trên TV cần ảnh và dòng thông tin
# Kỳ từ rộng tới hẹp: cột thông tin của màn “Kỷ lục mới” lấy kỳ rộng nhất mà cú đó phá
WIDEST_FIRST: tuple[VideoPeriod, ...] = ("all", "year", "month", "week")
BAR_FLOOR_KMH = 200
# T-047: chỉ số đo đã duyệt mới tính. Người dùng 25/11: chỉ số đo từ camera AI (máy đo) – số đo
# Admin nhập / hội viên gửi (link YouTube) cũ vẫn giữ trong DB nhưng không tính hạng, kỷ lục, video
# hay mốc so kỷ lục của máy đo.
APPROVED = and_(SpeedRecord.status == "approved", SpeedRecord.source == "device")
ANONYMOUS = "Hội viên ẩn danh"


def period_bounds(period: Period, day: date) -> tuple[date, date]:
    """(ngày đầu, ngày cuối – tính cả) của kỳ chứa ``day``: tuần T2→CN, tháng, năm."""
    if period == "week":
        first = day - timedelta(days=day.weekday())
        return first, first + timedelta(days=6)
    if period == "month":
        first = day.replace(day=1)
        nxt = date(first.year + first.month // 12, first.month % 12 + 1, 1)
        return first, nxt - timedelta(days=1)
    return date(day.year, 1, 1), date(day.year, 12, 31)


def _at(day: date) -> datetime:
    return datetime.combine(day, time(), settings.tz)


def _measured_between(first: date, last: date) -> tuple:
    """Đo trong các ngày ``first`` → ``last`` (giờ VN, tính cả hai đầu)."""
    return (
        SpeedRecord.measured_at >= _at(first),
        SpeedRecord.measured_at < _at(last + timedelta(days=1)),
    )


async def eligible(session: AsyncSession, ids: set[int]) -> dict[int, members.RoomPerson]:
    """Hội viên Hoạt động có tài khoản liên kết, hoặc chưa có tài khoản nào (khách Host thêm – mục
    335 KV-4). Ngừng, tài khoản bị khóa / chưa xác minh thì không vào bảng."""
    people = await members.room_people(session, ids)
    active = {cid: p for cid, p in people.items() if p.is_active_member}
    phones = {p.phone for p in active.values()}
    linked = await auth.linked_phones(session, phones)
    unusable = await auth.phones_with_account(session, phones - linked)
    return {cid: p for cid, p in active.items() if p.phone not in unusable}


def _avatar_url(person: members.RoomPerson) -> str | None:
    return members.avatar_url(person.customer_id, person.avatar_etag)


def _viewer_avatar_url(
    person: members.RoomPerson, viewer_id: int | None, record_id: int
) -> str | None:
    """Khách lạ (``viewer_id`` None): link ảnh theo id số đo – link thường mang ``customer_id``."""
    if viewer_id is not None:
        return _avatar_url(person)
    if person.avatar_etag is None:
        return None
    path = f"{settings.API_PREFIX}/tv/records/{record_id}/avatar"
    return f"{path}?v={person.avatar_etag}&ma={tv_link.code()}"


# Thứ tự xếp hạng (T-053): mỗi cú một hạng, không đồng hạng
RANK_ORDER = (SpeedRecord.speed_kmh.desc(), SpeedRecord.measured_at, SpeedRecord.id)


def _ahead_of(r: SpeedRecord):
    """Điều kiện "xếp trên cú ``r``" – phải khớp ``RANK_ORDER``."""
    return or_(
        SpeedRecord.speed_kmh > r.speed_kmh,
        and_(
            SpeedRecord.speed_kmh == r.speed_kmh,
            or_(
                SpeedRecord.measured_at < r.measured_at,
                and_(SpeedRecord.measured_at == r.measured_at, SpeedRecord.id < r.id),
            ),
        ),
    )


async def _court_names(session: AsyncSession, rows: list[SpeedRecord]) -> dict[str, str]:
    if not any(r.court_code for r in rows):
        return {}
    return {c.code: c.name for c in (await engine.list_resources(session)).items}


async def _latest_day(session: AsyncSession) -> date | None:
    """Ngày (giờ VN) của cú đập gần nhất **lên được bảng** (đã duyệt, người còn đủ điều kiện)."""
    last_by_person = dict(
        (
            await session.execute(
                select(SpeedRecord.customer_id, func.max(SpeedRecord.measured_at))
                .where(APPROVED)
                .group_by(SpeedRecord.customer_id)
            )
        ).all()
    )
    people = await eligible(session, set(last_by_person))
    times = [at for cid, at in last_by_person.items() if cid in people]
    return max(times).astimezone(settings.tz).date() if times else None


async def _board(session: AsyncSession, period: Period, day: date):
    """(ngày đầu, ngày cuối, người lên bảng, điều kiện lọc cú đập) của kỳ chứa ``day``."""
    first, last = period_bounds(period, day)
    in_period = (APPROVED, *_measured_between(first, last))
    ids = set(await session.scalars(select(SpeedRecord.customer_id).where(*in_period).distinct()))
    people = await eligible(session, ids)
    return first, last, people, (*in_period, SpeedRecord.customer_id.in_(sorted(people)))


async def ranking(
    session: AsyncSession, customer_id: int | None, period: Period, day: date
) -> SpeedRanking:
    """Xếp theo **từng cú đập** (T-053, đổi T-030): một người chiếm được nhiều bậc. Chỉ lấy lên bộ
    nhớ các cú hiện ra (top 10 + cú tốt nhất của mình); còn lại đếm bằng SQL.
    ``customer_id`` None = khách lạ (màn hình TV): không có "Hạng của tôi"."""
    first, last, people, conds = await _board(session, period, day)
    total = await session.scalar(select(func.count()).select_from(SpeedRecord).where(*conds)) or 0
    top = list(
        await session.scalars(select(SpeedRecord).where(*conds).order_by(*RANK_ORDER).limit(TOP))
    )
    mine = None
    if customer_id in people:
        mine = await session.scalar(
            select(SpeedRecord)
            .where(*conds, SpeedRecord.customer_id == customer_id)
            .order_by(*RANK_ORDER)
            .limit(1)
        )
    courts = await _court_names(session, [*top, *([mine] if mine else [])])
    # Cột thông tin cạnh video: nạp gộp một lần cho những người được phép lộ (mình, hoặc đang bật)
    cards, played = await _profiles(
        session,
        {
            r.customer_id
            for r in (*top, *([mine] if mine else []))
            if r.customer_id == customer_id or people[r.customer_id].show_on_records
        },
    )

    def card(cid: int) -> dict:
        return _card_fields(cards.get(cid), played.get(cid))

    def row(rank: int, r: SpeedRecord) -> SpeedRankingRow:
        p = people[r.customer_id]
        is_me = r.customer_id == customer_id
        shown = is_me or p.show_on_records
        return SpeedRankingRow(
            rank=rank,
            display_name=p.display_name if shown else ANONYMOUS,
            avatar_url=_viewer_avatar_url(p, customer_id, r.id) if shown else None,
            speed_kmh=r.speed_kmh,
            measured_at=r.measured_at,
            resource_name=courts.get(r.court_code) if r.court_code else None,
            is_me=is_me,
            video=video.parse(r.video_url),
            **card(r.customer_id),
        )

    me = None
    if mine is not None:
        ahead = await session.scalar(
            select(func.count()).select_from(SpeedRecord).where(*conds, _ahead_of(mine))
        )
        rank = (ahead or 0) + 1
        person = people[customer_id]
        me = SpeedMe(
            rank=rank,
            display_name=person.display_name,
            avatar_url=_avatar_url(person),
            speed_kmh=mine.speed_kmh,
            measured_at=mine.measured_at,
            resource_name=courts.get(mine.court_code) if mine.court_code else None,
            gap_to_top10=top[TOP - 1].speed_kmh - mine.speed_kmh if rank > TOP else None,
            video=video.parse(mine.video_url),
            **card(customer_id),
        )
    return SpeedRanking(
        period=period,
        start=first,
        end=last,
        total_members=len(people),
        total_records=total,
        top=[row(rank, r) for rank, r in enumerate(top, start=1)],
        me=me,
        bar_floor_kmh=BAR_FLOOR_KMH,
        latest_day=await _latest_day(session) if total == 0 else None,
    )


async def record_kmh(session: AsyncSession, customer_id: int) -> int | None:
    """Kỷ lục mọi thời gian của một hội viên (km/h) – None khi chưa có số đo."""
    return await session.scalar(
        select(func.max(SpeedRecord.speed_kmh)).where(
            APPROVED, SpeedRecord.customer_id == customer_id
        )
    )


async def month_best(session: AsyncSession, customer_id: int, day: date) -> int | None:
    """Số đo cao nhất của hội viên trong tháng chứa ``day`` (giờ VN) – T-036."""
    first, last = period_bounds("month", day)
    return await session.scalar(
        select(func.max(SpeedRecord.speed_kmh)).where(
            APPROVED,
            SpeedRecord.customer_id == customer_id,
            SpeedRecord.measured_at >= _at(first),
            SpeedRecord.measured_at < _at(last + timedelta(days=1)),
        )
    )


@dataclass(frozen=True)
class RecordBreak:
    """Một lần phá kỷ lục toàn cụm (T-036). ``customer_id`` chỉ dùng nội bộ, không trả ra API."""

    customer_id: int
    shown: bool  # người xem được thấy tên (mình, hoặc người đó bật Hiện trên kỷ lục)
    display_name: str
    avatar_url: str | None
    speed_kmh: int
    delta_kmh: int | None  # so với kỷ lục cụm trước đó; None = số đo đầu tiên của cụm
    measured_at: datetime
    court_code: str | None
    is_current: bool
    video_url: str | None = None  # T-046: link Admin gắn (phát cả khi người đó ẩn danh)
    id: int = 0
    previous_kmh: int | None = None  # kỷ lục ngay trước; None = số đo đầu tiên của cụm
    video_set_at: datetime | None = None  # T-048: lần dán link mới nhất


async def club_record_breaks(
    session: AsyncSession,
    viewer_id: int | None,
    limit: int | None,
    bounds: tuple[date, date] | None = None,
) -> list[RecordBreak]:
    """``limit`` lần phá kỷ lục cụm gần nhất, mới nhất trước (``None`` = cả chuỗi – T-048).
    ``viewer_id`` None = khách lạ (màn hình TV): không ai là "mình".

    Đi theo thời gian, mỗi số đo vượt mức cao nhất trước đó của cả cụm là một lần phá. Chỉ tính số
    đo của hội viên đủ điều kiện như Bảng xếp hạng (``eligible``). Ẩn danh như T-030.
    ``bounds`` (ngày đầu, ngày cuối): chuỗi **riêng của kỳ đó**, tính lại từ đầu.
    """
    ids = set(await session.scalars(select(SpeedRecord.customer_id).where(APPROVED).distinct()))
    people = await eligible(session, ids)
    if not people:
        return []
    previous = func.max(SpeedRecord.speed_kmh).over(
        order_by=(SpeedRecord.measured_at, SpeedRecord.id), rows=(None, -1)
    )
    ranked = (
        select(
            SpeedRecord.customer_id,
            SpeedRecord.speed_kmh,
            SpeedRecord.measured_at,
            SpeedRecord.court_code,
            SpeedRecord.video_url,
            SpeedRecord.video_set_at,
            SpeedRecord.id,
            previous.label("previous"),
        )
        .where(
            APPROVED,
            SpeedRecord.customer_id.in_(sorted(people)),
            *(_measured_between(*bounds) if bounds else ()),
        )
        .subquery()
    )
    rows = (
        await session.execute(
            select(ranked)
            .where((ranked.c.previous.is_(None)) | (ranked.c.speed_kmh > ranked.c.previous))
            .order_by(ranked.c.measured_at.desc(), ranked.c.id.desc())
            .limit(limit)
        )
    ).all()
    out = []
    for i, r in enumerate(rows):
        p = people[r.customer_id]
        shown = r.customer_id == viewer_id or p.show_on_records
        out.append(
            RecordBreak(
                customer_id=r.customer_id,
                shown=shown,
                display_name=p.display_name if shown else ANONYMOUS,
                avatar_url=_viewer_avatar_url(p, viewer_id, r.id) if shown else None,
                speed_kmh=r.speed_kmh,
                delta_kmh=None if r.previous is None else r.speed_kmh - r.previous,
                measured_at=r.measured_at,
                court_code=r.court_code,
                is_current=i == 0,
                video_url=r.video_url,
                id=r.id,
                previous_kmh=r.previous,
                video_set_at=r.video_set_at,
            )
        )
    return out


# ------------------------------------------------------------------ dòng thời gian (T-048)


def _local_date(at: datetime) -> date:
    return at.astimezone(settings.tz).date()


def _play_stats(s: rooms.CareerStats | None) -> PlayStats | None:
    if s is None:
        return None
    return PlayStats(matches=s.matches, wins=s.wins, losses=s.matches - s.wins)


async def _profiles(
    session: AsyncSession, ids: set[int]
) -> tuple[dict[int, members.RecordCard], dict[int, rooms.CareerStats]]:
    """Hồ sơ trên thẻ và tổng thắng / thua mọi thời gian, nạp gộp. ``ids`` chỉ gồm người được phép
    lộ: người ẩn danh không nạp, nên không có đường lộ."""
    return (
        await members.record_cards(session, ids),
        await rooms.career_stats(session, ids),
    )


def _card_fields(card: members.RecordCard | None, stats: rooms.CareerStats | None) -> dict:
    """Các ô hồ sơ chung của thẻ kỷ lục và dòng xếp hạng (ẩn danh: truyền None cả hai)."""
    return {
        "nickname": card.nickname if card else None,
        "tier": card.tier if card else None,
        "racket": card.racket if card else None,
        "play_stats": _play_stats(stats),
    }


async def record_breaks(
    session: AsyncSession,
    viewer_id: int,
    period: VideoPeriod,
    today: date,
    day: date | None = None,
) -> RecordBreakList:
    """Dòng thời gian phá kỷ lục của kỳ chứa ``day`` (mặc định ``today``). Mỗi kỳ là một chuỗi
    riêng: mốc đầu, chênh lệch, kỷ lục trước, số ngày giữ, người đang giữ đều tính trong kỳ."""
    first = last = None
    if period != "all":
        first, last = period_bounds(period, day or today)
    chain = await _held_chain(session, viewer_id, today, (first, last) if first else None)
    items = await _break_items(session, viewer_id, chain)
    return RecordBreakList(period=period, start=first, end=last, items=items)


async def record_break(
    session: AsyncSession, viewer_id: int | None, record_id: int, today: date
) -> LiveRecordBreak | None:
    """Dòng "phá kỷ lục" của **một cú** ở kỳ rộng nhất mà nó phá (mọi thời gian → năm → tháng →
    tuần, các kỳ chứa ngày đo). None: không có số đo đó, hoặc không phá kỷ lục của kỳ nào."""
    at = await session.scalar(
        select(SpeedRecord.measured_at).where(SpeedRecord.id == record_id, APPROVED)
    )
    if at is None:
        return None
    for period in WIDEST_FIRST:
        bounds = None if period == "all" else period_bounds(period, _local_date(at))
        chain = await _held_chain(session, viewer_id, today, bounds)
        found = [entry for entry in chain if entry[0].id == record_id]
        if found:
            (item,) = await _break_items(session, viewer_id, found)
            return LiveRecordBreak(period=period, item=item)
    return None


def measured_recently(measured_at: datetime, now: datetime) -> bool:
    return measured_at >= now - TV_RECENT


async def tv_record_break(
    session: AsyncSession, record_id: int, now: datetime
) -> LiveRecordBreak | None:
    """Như ``record_break`` cho màn hình TV (khách lạ), chỉ với cú vừa đo trong ``TV_RECENT``."""
    at = await session.scalar(select(SpeedRecord.measured_at).where(SpeedRecord.id == record_id))
    if at is None or not measured_recently(at, now):
        return None
    return await record_break(session, None, record_id, _local_date(now))


async def tv_avatar_owner(session: AsyncSession, record_id: int, now: datetime) -> int | None:
    """Người của số đo **đang lên được TV** (một dòng trên Bảng xếp hạng của kỳ nào đó, hoặc vừa đo
    trong ``TV_RECENT``) và đang cho khách lạ thấy tên; còn lại None – dò id không lấy được ảnh của
    mọi hội viên."""
    r = await session.scalar(select(SpeedRecord).where(SpeedRecord.id == record_id, APPROVED))
    if r is None:
        return None
    p = (await eligible(session, {r.customer_id})).get(r.customer_id)
    if p is None or not p.show_on_records:
        return None
    if measured_recently(r.measured_at, now) or await _on_a_board(session, r):
        return r.customer_id
    return None


async def _on_a_board(session: AsyncSession, r: SpeedRecord) -> bool:
    day = _local_date(r.measured_at)
    # Trong top của năm thì cũng trong top của tháng đó, nên chỉ cần xét tuần và tháng
    for period in ("week", "month"):
        *_, conds = await _board(session, period, day)
        ahead = await session.scalar(
            select(func.count()).select_from(SpeedRecord).where(*conds, _ahead_of(r))
        )
        if ahead < TOP:
            return True
    return False


async def _held_chain(
    session: AsyncSession,
    viewer_id: int | None,
    today: date,
    bounds: tuple[date, date] | None = None,
) -> list[tuple[RecordBreak, int]]:
    """Chuỗi phá kỷ lục (toàn bộ, hoặc của kỳ ``bounds``), mới nhất trước, kèm số ngày giữ."""
    chain = await club_record_breaks(session, viewer_id, None, bounds)
    days = [_local_date(b.measured_at) for b in chain]
    # Người đang giữ: tính tới hôm nay, kỳ đã qua thì tới ngày cuối kỳ
    until = today if bounds is None else min(today, bounds[1])
    # Mới nhất trước: lần sau của dòng i là dòng i - 1. Số đo được lệch 1 phút nên chặn âm
    return [
        (b, max(0, ((days[i - 1] if i else until) - days[i]).days)) for i, b in enumerate(chain)
    ]


async def _break_items(
    session: AsyncSession, viewer_id: int | None, shown: list[tuple[RecordBreak, int]]
) -> list[RecordBreakItem]:
    """Dòng trả ra API của các lần phá kỷ lục (kèm số ngày giữ)."""
    cards, played = await _profiles(session, {b.customer_id for b, _ in shown if b.shown})
    courts = await engine.resource_names(session) if any(b.court_code for b, _ in shown) else {}
    items = []
    for b, held_days in shown:
        clip = video.parse(b.video_url)
        card = cards.get(b.customer_id) if b.shown else None
        items.append(
            RecordBreakItem(
                id=b.id,
                speed_kmh=b.speed_kmh,
                delta_kmh=b.delta_kmh,
                previous_kmh=b.previous_kmh,
                is_current=b.is_current,
                is_baseline=b.previous_kmh is None,
                held_days=held_days,
                measured_at=b.measured_at,
                label_date=_local_date(
                    b.video_set_at if clip and b.video_set_at else b.measured_at
                ),
                # Riêng API này: họ tên thật + biệt danh (người dùng chốt 06/11)
                display_name=card.full_name if card else b.display_name,
                avatar_url=b.avatar_url,
                resource_name=courts.get(b.court_code) if b.court_code else None,
                is_me=b.customer_id == viewer_id,
                video=clip,
                **_card_fields(card, played.get(b.customer_id) if b.shown else None),
            )
        )
    return items


# ------------------------------------------------------------------ tin trực tiếp (máy đo)


async def live_card(
    session: AsyncSession, record_id: int, viewer_id: int | None
) -> LiveRecord | None:
    """``viewer_id`` None = khách lạ (màn hình TV)."""
    r = await session.scalar(select(SpeedRecord).where(SpeedRecord.id == record_id, APPROVED))
    if r is None:
        return None
    p = (await eligible(session, {r.customer_id})).get(r.customer_id)
    if p is None:
        return None
    courts = await engine.resource_names(session) if r.court_code else {}
    is_me = r.customer_id == viewer_id
    shown = is_me or p.show_on_records
    return LiveRecord(
        record_id=r.id,
        speed_kmh=r.speed_kmh,
        measured_at=r.measured_at,
        display_name=p.display_name if shown else ANONYMOUS,
        avatar_url=_viewer_avatar_url(p, viewer_id, r.id) if shown else None,
        resource_name=courts.get(r.court_code) if r.court_code else None,
        is_me=is_me,
        video=video.parse(r.video_url),
    )


# ------------------------------------------------------------------ Video & kỷ lục (T-046)

VIDEO_LIMIT = 60


async def record_videos(
    session: AsyncSession, viewer_id: int, period: VideoPeriod, day: date
) -> RecordVideoList:
    """Số đo có video trong kỳ (tuần / tháng / năm / mọi thời gian), mới nhất trước. Chỉ hội viên
    đủ điều kiện như Bảng xếp hạng; ẩn danh như T-030 (video vẫn phát, tên ẩn)."""
    conds = [APPROVED, SpeedRecord.video_url.is_not(None)]
    first = last = None
    if period != "all":
        first, last = period_bounds(period, day)
        conds += [
            SpeedRecord.measured_at >= _at(first),
            SpeedRecord.measured_at < _at(last + timedelta(days=1)),
        ]
    rows = list(
        await session.scalars(
            select(SpeedRecord)
            .where(*conds)
            .order_by(SpeedRecord.measured_at.desc(), SpeedRecord.id.desc())
            .limit(VIDEO_LIMIT * 2)
        )
    )
    people = await eligible(session, {r.customer_id for r in rows})
    courts = await engine.resource_names(session) if any(r.court_code for r in rows) else {}
    items = []
    for r in rows:
        p = people.get(r.customer_id)
        clip = video.parse(r.video_url)
        if p is None or clip is None:
            continue
        is_me = r.customer_id == viewer_id
        shown = is_me or p.show_on_records
        items.append(
            RecordVideoCard(
                speed_kmh=r.speed_kmh,
                measured_at=r.measured_at,
                display_name=p.display_name if shown else ANONYMOUS,
                avatar_url=_avatar_url(p) if shown else None,
                resource_name=courts.get(r.court_code) if r.court_code else None,
                is_me=is_me,
                video=clip,
            )
        )
    return RecordVideoList(period=period, start=first, end=last, items=items[:VIDEO_LIMIT])
