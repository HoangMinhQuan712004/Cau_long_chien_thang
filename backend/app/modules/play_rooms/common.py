"""Phần dùng chung của phòng chơi: hằng số, người thao tác, điều kiện Host, khóa phòng."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditActor, audit, audit_detail
from app.core.config import settings
from app.modules.auth import api as auth
from app.modules.booking_engine import api as engine
from app.modules.members import api as members
from app.modules.play_rooms import errors
from app.modules.play_rooms.models import PlayMatch, PlayRoom, PlayRoomMember, PlayRoomRequest
from app.modules.play_rooms.schemas import PersonOut

CAPACITY = 8  # người / sân, tính cả Host
CLOSE_GRACE = timedelta(minutes=10)  # hết giờ + 10 phút -> phòng khóa (AC3)
START_EARLY = timedelta(minutes=15)  # bắt đầu trận được từ 15 phút trước giờ (AC16)


@dataclass(frozen=True)
class Me:
    """Hội viên đang thao tác (theo phiên)."""

    user_id: int
    customer_id: int

    @property
    def idem_key(self) -> str:
        return f"customer:{self.user_id}"


@dataclass(frozen=True)
class Manager:
    """Người quản trị có ``play_rooms.manage``, điều khiển phòng thay Host (mục 335)."""

    audit_actor: AuditActor


# Ai đang điều khiển phòng. Luật nghiệp vụ như nhau; khác ở ``operated_room``, nhật ký, câu báo tin
Operator = Me | Manager


def closes_at(room: PlayRoom) -> datetime:
    return room.end_at + CLOSE_GRACE


def is_closed(room: PlayRoom, now: datetime) -> bool:
    return room.status == "closed" or now >= closes_at(room)


def hm(t: datetime) -> str:
    local = t.astimezone(settings.tz)
    return f"{local.hour}h" if local.minute == 0 else f"{local.hour}h{local.minute:02d}"


def room_label(room: PlayRoom) -> str:
    """'Sân 1 · 18h–19h' – dùng trong thông báo."""
    return f"{room.resource_name} · {hm(room.start_at)}–{hm(room.end_at)}"


def room_link(room_id: int) -> str:
    return f"/hoi-vien/phong/{room_id}"


def avatar_url(person: members.RoomPerson | None) -> str | None:
    return members.avatar_url(person.customer_id, person.avatar_etag) if person else None


def person_out(person: members.RoomPerson | None) -> PersonOut:
    return PersonOut(
        display_name=person.display_name if person else "Hội viên",
        avatar_url=avatar_url(person),
    )


def name_of(people: dict[int, members.RoomPerson], customer_id: int) -> str:
    p = people.get(customer_id)
    return p.display_name if p else "Hội viên"


async def eligible(session: AsyncSession, customer_ids: set[int]) -> set[int]:
    """Hội viên **Hoạt động** có tài khoản liên kết (T-017 AC2, AC9) – xét lúc đọc / thao tác."""
    people = await members.room_people(session, customer_ids)
    active = {cid: p for cid, p in people.items() if p.is_active_member}
    linked = await auth.linked_phones(session, {p.phone for p in active.values()})
    return {cid for cid, p in active.items() if p.phone in linked}


async def without_account(session: AsyncSession, people: Iterable[members.RoomPerson]) -> set[int]:
    """Id những người chưa có tài khoản: khách ở quầy (hồ sơ tạm), hội viên Hoạt động mà SĐT chưa
    gắn tài khoản nào. Tài khoản khóa / chưa xác minh, hội viên Ngừng thì không tính."""
    people = list(people)
    guests = {p.customer_id for p in people if p.member_code is None}
    active = [p for p in people if p.is_active_member]
    used = await auth.phones_with_account(session, {p.phone for p in active})
    return guests | {p.customer_id for p in active if p.phone not in used}


async def booked_by(session: AsyncSession, rooms: list[PlayRoom], customer_id: int) -> set[str]:
    """Mã booking của những phòng mà ``customer_id`` là người đặt sân (mua tại quầy / online)."""
    refs = await members.booking_refs_of(session, customer_id)
    return await engine.booking_codes_owned_by(session, [r.booking_code for r in rooms], refs)


def actor(me: Me, people: dict[int, members.RoomPerson]) -> AuditActor:
    p = people.get(me.customer_id)
    code = p.member_code if p and p.member_code else str(me.customer_id)
    return AuditActor(type="customer", id=me.user_id, label=f"Hội viên · {code}")


async def audit_room(
    session: AsyncSession, by: Operator, action: str, room: PlayRoom, changes: list, **extra
) -> None:
    """Nhật ký điều khiển phòng. Người quản trị ghi mã riêng ``room.admin.…`` để hiện ở Lịch sử thao
    tác; việc Host tự làm giữ mã ``room.…``, không hiện ở đó."""
    if isinstance(by, Manager):
        who, action = by.audit_actor, action.replace("room.", "room.admin.", 1)
    else:
        who = actor(by, await members.room_people(session, {by.customer_id}))
    detail = audit_detail(room.booking_code, room_label(room), changes, room_id=room.id, **extra)
    audit(session, who, action, "play_room", str(room.id), detail)


async def lock_room(session: AsyncSession, room_id: int) -> PlayRoom:
    """Khóa dòng phòng (``FOR UPDATE``): mọi thao tác ghi trên một phòng chạy lần lượt (AC10)."""
    room = await session.scalar(
        select(PlayRoom)
        .where(PlayRoom.id == room_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if room is None:
        raise errors.not_found()
    return room


async def stopped_by_cancel(session: AsyncSession, room: PlayRoom) -> bool:
    """Booking bị hủy trước giờ kết thúc: phòng không ghi được nữa, đúng ngay sau commit, không chờ
    worker đóng phòng. Hủy từ giờ kết thúc trở đi chỉ là trừ tiền, phòng không đổi (T-052)."""
    return bool(await engine.cancelled_before_end_codes(session, [room.booking_code]))


async def _has_finished_match(session: AsyncSession, room_id: int) -> bool:
    found = await session.scalar(
        select(PlayMatch.id)
        .where(PlayMatch.room_id == room_id, PlayMatch.status == "finished")
        .limit(1)
    )
    return found is not None


async def _hidden_by_cancel(session: AsyncSession, room: PlayRoom) -> bool:
    if not await engine.cancelled_booking_codes(session, [room.booking_code]):
        return False
    if await _has_finished_match(session, room.id):
        return False
    return is_closed(room, datetime.now(UTC)) or await stopped_by_cancel(session, room)


async def visible_room(session: AsyncSession, room_id: int) -> PlayRoom:
    """Khóa phòng để thao tác. Phòng có Host đủ điều kiện, không thì 404 (ẩn – AC2 chốt 31/10).
    Booking đã hủy -> 404 ngay, không chờ worker đóng phòng (T-051). Trừ (T-052): phòng có trận đã
    xong vẫn mở được từ Lịch sử chơi; hủy từ giờ kết thúc trở đi thì phòng dùng tiếp tới khi hết ân
    hạn."""
    room = await lock_room(session, room_id)
    if room.host_customer_id not in await eligible(session, {room.host_customer_id}):
        raise errors.not_found()
    if await _hidden_by_cancel(session, room):
        raise errors.not_found()
    return room


async def is_ended(session: AsyncSession, room: PlayRoom, now: datetime) -> bool:
    """Phòng đã kết thúc (T-054): đã đóng, hết giờ + ân hạn, hoặc booking đã hủy."""
    return is_closed(room, now) or bool(
        await engine.cancelled_booking_codes(session, [room.booking_code])
    )


async def rooms_entered(session: AsyncSession, customer_id: int, rooms: list[PlayRoom]) -> set[int]:
    """Id các phòng mà ``customer_id`` là "người trong phòng" (T-054): Host, hoặc **từng** là thành
    viên, kể cả đã rời / bị mời ra; người chỉ xin vào / được mời thì không tính.

    Rời / mời ra xóa dòng thành viên, nên "từng" suy từ dấu vết còn lại: chủ đơn (Host đầu tiên),
    yêu cầu / lời mời đã ``accepted`` (người quản trị thêm thẳng cũng ghi một dòng như vậy), và đội
    trong các trận.
    """
    if not rooms:
        return set()
    ids = [r.id for r in rooms]
    found = {r.id for r in rooms if r.host_customer_id == customer_id}
    found |= set(
        await session.scalars(
            select(PlayRoomMember.room_id).where(
                PlayRoomMember.room_id.in_(ids), PlayRoomMember.customer_id == customer_id
            )
        )
    )
    found |= set(
        await session.scalars(
            select(PlayRoomRequest.room_id).where(
                PlayRoomRequest.room_id.in_(ids),
                PlayRoomRequest.customer_id == customer_id,
                PlayRoomRequest.status == "accepted",
            )
        )
    )
    found |= set(
        await session.scalars(
            select(PlayMatch.room_id).where(
                PlayMatch.room_id.in_(ids),
                or_(
                    PlayMatch.team_a.contains([customer_id]),
                    PlayMatch.team_b.contains([customer_id]),
                ),
            )
        )
    )
    owned = await booked_by(session, rooms, customer_id)
    return found | {r.id for r in rooms if r.booking_code in owned}


async def readable_room(session: AsyncSession, customer_id: int, room_id: int) -> PlayRoom:
    """Phòng để đọc. Đã kết thúc, hoặc Host **chưa có tài khoản** (khách quầy, khách Host thêm – mục
    335), thì chỉ người từng ở trong phòng xem được (Lịch sử chơi); người khác 404 giống hệt phòng
    không tồn tại (T-054): id tuần tự, nếu không ai cũng quét được ai chơi với ai. Host không đủ
    điều kiện vì lý do khác (Ngừng, tài khoản khóa) -> 404 với mọi người (T-017 AC2)."""
    room = await session.get(PlayRoom, room_id)
    if room is None or await _hidden_by_cancel(session, room):
        raise errors.not_found()
    host = room.host_customer_id
    shown = bool(await eligible(session, {host}))
    if not shown:
        people = await members.room_people(session, {host})
        if not await without_account(session, people.values()):
            raise errors.not_found()
    public = shown and not await is_ended(session, room, datetime.now(UTC))
    if not public and not await rooms_entered(session, customer_id, [room]):
        raise errors.not_found()
    return room


async def writable_room(
    session: AsyncSession, room_id: int, version: int | None, now: datetime
) -> PlayRoom:
    """Khóa + kiểm: 404 (không có / ẩn) -> E-ROOM-1 (đã đóng) -> E-ROOM-6 (``version`` cũ)."""
    room = await visible_room(session, room_id)
    await _check_writable(session, room, version, now)
    return room


async def is_writable(session: AsyncSession, room: PlayRoom, now: datetime) -> bool:
    return not is_closed(room, now) and not await stopped_by_cancel(session, room)


async def _check_writable(
    session: AsyncSession, room: PlayRoom, version: int | None, now: datetime
) -> None:
    if not await is_writable(session, room, now):
        raise errors.closed()
    if version is not None and version != room.version:
        raise errors.stale()


async def operated_room(
    session: AsyncSession, by: Operator, room_id: int, version: int, now: datetime
) -> PlayRoom:
    """Khóa phòng cho người điều khiển. Hội viên phải đúng là Host (E-ROOM-7). Người quản trị vào
    được cả phòng đang ẩn vì Host không đủ điều kiện; phòng đã đóng / hủy vẫn E-ROOM-1."""
    if isinstance(by, Manager):
        room = await lock_room(session, room_id)
        await _check_writable(session, room, version, now)
        return room
    room = await writable_room(session, room_id, version, now)
    if room.host_customer_id != by.customer_id:
        raise errors.host_only()
    return room


def touch(room: PlayRoom) -> None:
    room.version += 1


async def member_rows(session: AsyncSession, room_id: int) -> list[PlayRoomMember]:
    return list(
        await session.scalars(
            select(PlayRoomMember)
            .where(PlayRoomMember.room_id == room_id)
            .order_by(PlayRoomMember.joined_at, PlayRoomMember.id)
        )
    )


async def member_row(
    session: AsyncSession, room_id: int, customer_id: int
) -> PlayRoomMember | None:
    return await session.scalar(
        select(PlayRoomMember).where(
            PlayRoomMember.room_id == room_id, PlayRoomMember.customer_id == customer_id
        )
    )


async def member_count(session: AsyncSession, room_id: int) -> int:
    count = await session.scalar(select(func.count()).where(PlayRoomMember.room_id == room_id))
    return count or 0


async def active_match(session: AsyncSession, room_id: int) -> PlayMatch | None:
    """Trận vừa bốc / đang chơi (tối đa một mỗi phòng)."""
    return await session.scalar(
        select(PlayMatch).where(
            PlayMatch.room_id == room_id, PlayMatch.status.in_(("drawn", "playing"))
        )
    )


async def release_player(session: AsyncSession, room_id: int, customer_id: int, me: bool) -> None:
    """Trước khi một người ra khỏi phòng: đang chơi -> E-ROOM-5; đã được bốc -> xóa kết quả bốc."""
    match = await active_match(session, room_id)
    if match is None or customer_id not in (*match.team_a, *match.team_b):
        return
    if match.status == "playing":
        raise errors.in_match(match.no, me)
    await session.delete(match)
    await session.flush()
