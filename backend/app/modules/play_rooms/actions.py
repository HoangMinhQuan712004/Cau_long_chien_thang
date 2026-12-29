"""Thao tác ghi trên phòng (T-017 AC8–AC12) – không commit (router chạy qua ``Idempotency.run``).

Mọi thao tác khóa dòng phòng (``FOR UPDATE``) trước khi đếm người -> ≤ 8 người kể cả khi duyệt /
nhận lời cùng lúc (AC10). Đổi gì trên phòng thì ``version + 1`` (AC21).
"""

import secrets
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ratelimit
from app.core.audit import audit, audit_change, audit_detail
from app.core.privacy import mask_phone
from app.modules.booking_engine import api as engine
from app.modules.member_inbox import api as inbox
from app.modules.members import api as members
from app.modules.play_rooms import errors, tiers
from app.modules.play_rooms.common import (
    CAPACITY,
    Manager,
    Me,
    Operator,
    actor,
    audit_room,
    booked_by,
    eligible,
    is_ended,
    lock_room,
    member_count,
    member_row,
    member_rows,
    name_of,
    operated_room,
    release_player,
    room_label,
    room_link,
    touch,
    visible_room,
    without_account,
    writable_room,
)
from app.modules.play_rooms.lifecycle import close_room, ensure_rooms
from app.modules.play_rooms.models import PlayRoom, PlayRoomMember, PlayRoomRequest

JOIN_PER_DAY = 10  # yêu cầu xin vào / người / ngày (AC8)
GUESTS_PER_DAY = 15  # khách vãng lai / Host / ngày, mọi phòng (mục 335, KV-5)
INVITES_PER_HOUR = 20  # lời mời / Host / giờ – chống dò SĐT (AC9)


async def _ensure_space(session: AsyncSession, room: PlayRoom) -> None:
    if await member_count(session, room.id) >= CAPACITY:
        raise errors.full()


def _add_member(session: AsyncSession, room: PlayRoom, customer_id: int, now: datetime) -> None:
    """Vào phòng = đứng cuối Hàng chờ (AC13)."""
    session.add(
        PlayRoomMember(room_id=room.id, customer_id=customer_id, waiting_since=now, joined_at=now)
    )


async def _close_pending(
    session: AsyncSession, room_id: int, customer_id: int, kind: str, status: str, now: datetime
) -> None:
    await session.execute(
        update(PlayRoomRequest)
        .where(
            PlayRoomRequest.room_id == room_id,
            PlayRoomRequest.customer_id == customer_id,
            PlayRoomRequest.kind == kind,
            PlayRoomRequest.status == "pending",
        )
        .values(status=status, decided_at=now)
    )


def _notify(
    session: AsyncSession,
    room: PlayRoom,
    customer_id: int,
    kind: str,
    text: str,
    push_text: str | None = None,
) -> None:
    extra = {"push_text": push_text} if push_text else {}
    inbox.notify(session, customer_id, kind, text, room_link(room.id), room_id=room.id, **extra)


async def _can_open(session: AsyncSession, room: PlayRoom, customer_id: int) -> bool:
    """Người này có tài khoản và phòng đang hiện với hội viên (Host đủ điều kiện). Không thì thôi
    báo tin: link phòng sẽ ra 404 (KV-17)."""
    ids = {customer_id, room.host_customer_id}
    return await eligible(session, ids) == ids


async def _pending(
    session: AsyncSession, room_id: int, customer_id: int, kind: str
) -> PlayRoomRequest | None:
    return await session.scalar(
        select(PlayRoomRequest).where(
            PlayRoomRequest.room_id == room_id,
            PlayRoomRequest.customer_id == customer_id,
            PlayRoomRequest.kind == kind,
            PlayRoomRequest.status == "pending",
        )
    )


# ------------------------------------------------------------------ xin vào (AC8)


async def request_join(session: AsyncSession, me: Me, room_id: int, version: int) -> PlayRoom:
    now = datetime.now(UTC)
    room = await writable_room(session, room_id, version, now)
    # Buổi hủy sau giờ kết thúc: người trong phòng còn ghi được, nhưng không nhận thêm người (T-054)
    if await is_ended(session, room, now):
        raise errors.closed()
    if await member_row(session, room.id, me.customer_id) is not None:
        raise errors.already_in_room()
    await tiers.require(session, room, me.customer_id)
    await _ensure_space(session, room)
    if await _pending(session, room.id, me.customer_id, "join") is not None:
        return room  # đã xin – bấm lại không tạo thêm
    retry_after = await ratelimit.check("room.join", str(me.customer_id), JOIN_PER_DAY, 86400)
    if retry_after is not None:
        raise ratelimit.too_many(retry_after)
    session.add(PlayRoomRequest(room_id=room.id, customer_id=me.customer_id, kind="join"))
    touch(room)
    people = await members.room_people(session, {me.customer_id})
    _notify(
        session,
        room,
        room.host_customer_id,
        "room.join_requested",
        f"{name_of(people, me.customer_id)} xin vào phòng {room_label(room)}.",
        # Màn hình khóa không hiện tên người (T-076)
        push_text=f"Có người xin vào phòng của bạn ({room_label(room)}).",
    )
    await session.flush()
    return room


async def cancel_join(session: AsyncSession, me: Me, room_id: int) -> PlayRoom:
    """Hủy "Xin vào" của mình (không cần ``version`` – chỉ đụng yêu cầu của chính mình)."""
    now = datetime.now(UTC)
    room = await writable_room(session, room_id, None, now)
    req = await _pending(session, room.id, me.customer_id, "join")
    if req is not None:
        req.status, req.decided_at = "cancelled", now
        touch(room)
        await session.flush()
    return room


async def decide_join(
    session: AsyncSession, me: Me, room_id: int, request_id: int, version: int, approve: bool
) -> PlayRoom:
    """Host duyệt / từ chối. Duyệt khi đã 8 người -> E-ROOM-2."""
    now = datetime.now(UTC)
    room = await operated_room(session, me, room_id, version, now)
    # Như xin vào: buổi đã kết thúc / hủy thì không nhận thêm người; từ chối vẫn được (T-054)
    if approve and await is_ended(session, room, now):
        raise errors.closed()
    req = await session.scalar(
        select(PlayRoomRequest).where(
            PlayRoomRequest.id == request_id,
            PlayRoomRequest.room_id == room.id,
            PlayRoomRequest.kind == "join",
        )
    )
    if req is None:
        raise errors.not_found()
    if req.status != "pending":
        raise errors.stale()
    people = await members.room_people(session, {me.customer_id, req.customer_id})
    if approve and await member_row(session, room.id, req.customer_id) is None:
        await tiers.require(session, room, req.customer_id)
        await _ensure_space(session, room)
        _add_member(session, room, req.customer_id, now)
        await _close_pending(session, room.id, req.customer_id, "invite", "cancelled", now)
    req.status, req.decided_at = ("accepted" if approve else "rejected"), now
    touch(room)
    if approve:
        _notify(
            session,
            room,
            req.customer_id,
            "room.join_approved",
            f"Host đã duyệt bạn vào phòng {room_label(room)}.",
        )
        audit(
            session,
            actor(me, people),
            "room.join_approved",
            "play_room",
            str(room.id),
            audit_detail(
                room.booking_code,
                room_label(room),
                [audit_change("Thành viên", None, name_of(people, req.customer_id))],
                room_id=room.id,
                customer_id=req.customer_id,
            ),
        )
    else:
        _notify(
            session,
            room,
            req.customer_id,
            "room.join_rejected",
            f"Host đã từ chối yêu cầu vào phòng {room_label(room)}.",
        )
    await session.flush()
    return room


# ------------------------------------------------------------------ mời (AC9)


async def invite(session: AsyncSession, me: Me, room_id: int, phone: str, version: int) -> PlayRoom:
    """Host mời bằng SĐT đầy đủ. Một câu E-ROOM-3 cho mọi lý do không mời được (SEC2)."""
    retry_after = await ratelimit.check(
        "room.invite", str(me.customer_id), INVITES_PER_HOUR, 3600
    )  # đếm cả lần mời lỗi – chống dò SĐT
    if retry_after is not None:
        raise ratelimit.too_many(retry_after)
    now = datetime.now(UTC)
    room = await operated_room(session, me, room_id, version, now)
    # Như xin vào / nhận lời mời: buổi đã kết thúc / hủy thì không mời thêm người (T-054)
    if await is_ended(session, room, now):
        raise errors.closed()
    target = await members.member_id_by_phone(session, phone)
    if target is None or target not in await eligible(session, {target}):
        raise errors.no_member_account()
    if target == me.customer_id or await member_row(session, room.id, target) is not None:
        raise errors.already_in_room()
    await tiers.require(session, room, target)
    await _ensure_space(session, room)
    if await _pending(session, room.id, target, "invite") is not None:
        return room  # đã mời, đang chờ
    session.add(
        PlayRoomRequest(
            room_id=room.id, customer_id=target, kind="invite", invited_by=me.customer_id
        )
    )
    touch(room)
    people = await members.room_people(session, {me.customer_id})
    _notify(
        session,
        room,
        target,
        "room.invited",
        f"{name_of(people, me.customer_id)} mời bạn vào phòng {room_label(room)}.",
    )
    await session.flush()
    return room


async def _my_invite(session: AsyncSession, me: Me, invite_id: int) -> PlayRoomRequest:
    req = await session.scalar(
        select(PlayRoomRequest).where(
            PlayRoomRequest.id == invite_id,
            PlayRoomRequest.kind == "invite",
            PlayRoomRequest.customer_id == me.customer_id,
        )
    )
    if req is None:  # lời mời của người khác -> 404 (không lộ)
        raise errors.not_found()
    return req


async def answer_invite(session: AsyncSession, me: Me, invite_id: int, accept: bool) -> PlayRoom:
    """Nhận lời (vào phòng, kiểm 8 người) / từ chối lời mời của chính mình."""
    now = datetime.now(UTC)
    req = await _my_invite(session, me, invite_id)
    room = await visible_room(session, req.room_id)
    await session.refresh(req)  # đọc lại sau khi đã khóa phòng
    if await is_ended(session, room, now):
        raise errors.closed()
    if req.status != "pending":
        raise errors.stale()
    if accept and await member_row(session, room.id, me.customer_id) is None:
        await tiers.require(session, room, me.customer_id)
        await _ensure_space(session, room)
        _add_member(session, room, me.customer_id, now)
        await _close_pending(session, room.id, me.customer_id, "join", "cancelled", now)
    req.status, req.decided_at = ("accepted" if accept else "rejected"), now
    touch(room)
    await session.flush()
    return room


# ------------------------------------------------------------------ rời, mời ra, chuyển Host


async def _hand_over(
    session: AsyncSession, room: PlayRoom, new_host: int, by: Operator, reason: str
) -> None:
    old = room.host_customer_id
    room.host_customer_id = new_host
    people = await members.room_people(session, {old, new_host})
    label = room_label(room)
    _notify(
        session,
        room,
        new_host,
        "room.host_assigned",
        f"Sân đã chuyển bạn làm Host phòng {label}."
        if isinstance(by, Manager)
        else f"Bạn đã trở thành Host phòng {label}.",
    )
    await audit_room(
        session,
        by,
        "room.host_transferred",
        room,
        [audit_change("Host", name_of(people, old), name_of(people, new_host))],
        reason=reason,
    )


async def leave(session: AsyncSession, me: Me, room_id: int, version: int) -> PlayRoom:
    """Rời phòng. Host rời -> Host mới ngẫu nhiên; không còn ai -> phòng đóng (AC11)."""
    now = datetime.now(UTC)
    room = await writable_room(session, room_id, version, now)
    row = await member_row(session, room.id, me.customer_id)
    if row is None:
        raise errors.stale()
    await release_player(session, room.id, me.customer_id, me=True)
    await session.delete(row)
    await session.flush()
    touch(room)
    if room.host_customer_id == me.customer_id:
        rest = await member_rows(session, room.id)
        if not rest:
            await close_room(session, room, now)
        else:
            # Ưu tiên người còn đủ điều kiện làm Host (hội viên Hoạt động có liên kết)
            ok = await eligible(session, {m.customer_id for m in rest})
            pool = [m.customer_id for m in rest if m.customer_id in ok] or [
                m.customer_id for m in rest
            ]
            await _hand_over(session, room, secrets.choice(pool), me, reason="host_left")
    await session.flush()
    return room


async def _target(
    session: AsyncSession, room: PlayRoom, by: Operator, member_id: int
) -> PlayRoomMember:
    row = await session.get(PlayRoomMember, member_id)
    if row is None or row.room_id != room.id:
        raise errors.not_found()
    if row.customer_id == room.host_customer_id:  # Host chọn chính mình -> 404
        raise errors.is_host() if isinstance(by, Manager) else errors.not_found()
    return row


async def kick(
    session: AsyncSession, by: Operator, room_id: int, member_id: int, version: int
) -> PlayRoom:
    """Host mời ra (AC12). Người đang chơi -> E-ROOM-5. Người bị mời ra có thể xin vào lại."""
    now = datetime.now(UTC)
    room = await operated_room(session, by, room_id, version, now)
    row = await _target(session, room, by, member_id)
    await release_player(session, room.id, row.customer_id, me=False)
    kicked = row.customer_id
    people = await members.room_people(session, {kicked})
    await session.delete(row)
    touch(room)
    if not isinstance(by, Manager):
        text = f"Bạn đã được mời ra khỏi phòng {room_label(room)}."
        _notify(session, room, kicked, "room.kicked", text)
    elif await _can_open(session, room, kicked):
        text = f"Sân đã mời bạn ra khỏi phòng {room_label(room)}."
        _notify(session, room, kicked, "room.kicked", text)
    await audit_room(
        session,
        by,
        "room.kicked",
        room,
        [audit_change("Thành viên", name_of(people, kicked), None)],
        customer_id=kicked,
    )
    await session.flush()
    return room


async def transfer_host(
    session: AsyncSession, by: Operator, room_id: int, member_id: int, version: int
) -> PlayRoom:
    now = datetime.now(UTC)
    room = await operated_room(session, by, room_id, version, now)
    row = await _target(session, room, by, member_id)
    if not await eligible(session, {row.customer_id}):
        raise errors.cannot_be_host(by_manager=isinstance(by, Manager))
    touch(room)
    await _hand_over(session, room, row.customer_id, by, reason="transfer")
    await session.flush()
    return room


# ------------------------------------------------------------------ thêm thẳng vào phòng (335)


async def _room_for_newcomer(
    session: AsyncSession, by: Operator, room_id: int, version: int, now: datetime
) -> PlayRoom:
    room = await operated_room(session, by, room_id, version, now)
    if await is_ended(session, room, now):  # như Host duyệt / mời (T-054)
        raise errors.closed()
    return room


async def _seat(
    session: AsyncSession,
    by: Operator,
    room: PlayRoom,
    customer_id: int,
    now: datetime,
    phone: str | None = None,
) -> PlayRoom:
    """Đưa thẳng vào phòng, cuối Hàng chờ; cùng luật khoảng hạng và 8 người với Host."""
    if await member_row(session, room.id, customer_id) is not None:
        raise errors.already_in_room()
    await tiers.require(session, room, customer_id)
    await _ensure_space(session, room)
    _add_member(session, room, customer_id, now)
    # Dấu "từng ở phòng" (``rooms_entered``): yêu cầu / lời mời đang chờ coi như được nhận; không có
    # thì ghi một lời mời đã nhận (``invited_by`` trống: không phải Host mời)
    settled = await session.scalars(
        update(PlayRoomRequest)
        .where(
            PlayRoomRequest.room_id == room.id,
            PlayRoomRequest.customer_id == customer_id,
            PlayRoomRequest.status == "pending",
        )
        .values(status="accepted", decided_at=now)
        .returning(PlayRoomRequest.id)
    )
    if not settled.all():
        session.add(
            PlayRoomRequest(
                room_id=room.id,
                customer_id=customer_id,
                kind="invite",
                status="accepted",
                decided_at=now,
            )
        )
    touch(room)
    if await _can_open(session, room, customer_id):
        _notify(
            session,
            room,
            customer_id,
            "room.added",
            f"Sân đã thêm bạn vào phòng {room_label(room)}.",
        )
    people = await members.room_people(session, {customer_id})
    changes = [audit_change("Thành viên", None, name_of(people, customer_id))]
    if phone is not None:
        changes.append(audit_change("SĐT", None, mask_phone(phone)))
    who = {"customer_id": customer_id, "member_code": people[customer_id].member_code}
    if isinstance(by, Manager):
        await audit_room(session, by, "room.member_added", room, changes, **who)
    else:  # việc của Host nhưng tạo hồ sơ: hiện ở Lịch sử thao tác để Admin tra
        changes.append(audit_change("Mã HV", None, who["member_code"]))
        audit(
            session,
            actor(by, await members.room_people(session, {by.customer_id})),
            "room.guest_added",
            "play_room",
            str(room.id),
            audit_detail(room.booking_code, room_label(room), changes, room_id=room.id, **who),
        )
    await session.flush()
    return room


async def add_member(
    session: AsyncSession, by: Manager, room_id: int, member_code: str, version: int
) -> PlayRoom:
    """Thêm hội viên có sẵn theo mã HV (có thể chưa có tài khoản). Hội viên Ngừng -> E-MEM-10."""
    now = datetime.now(UTC)
    room = await _room_for_newcomer(session, by, room_id, version, now)
    customer_id = await members.member_id_by_code(session, member_code)
    if customer_id is None:
        raise errors.member_not_found()
    person = (await members.room_people(session, {customer_id}))[customer_id]
    if not person.is_active_member:
        raise members.inactive_member(person.member_code, person.full_name)
    return await _seat(session, by, room, customer_id, now)


async def add_guest(
    session: AsyncSession, by: Manager, room_id: int, guest: members.MemberCreateIn, version: int
) -> PlayRoom:
    """Thêm khách mới: tạo hội viên có tài khoản (hoặc nâng hồ sơ tạm) rồi vào phòng, cùng một
    transaction: không vào được phòng thì không còn hồ sơ hay tài khoản nào."""
    now = datetime.now(UTC)
    room = await _room_for_newcomer(session, by, room_id, version, now)
    await _ensure_space(session, room)  # phòng đầy thì khỏi tạo hồ sơ
    customer_id = await members.add_guest(session, by.audit_actor, guest)
    phone = members.normalize_phone(guest.phone)
    return await _seat(session, by, room, customer_id, now, phone=phone)


async def add_guest_by_host(
    session: AsyncSession, me: Me, room_id: int, guest: members.MemberCreateIn, version: int
) -> PlayRoom:
    """Host thêm khách vãng lai vào phòng ngay: hội viên chưa có tài khoản, cùng transaction."""
    retry_after = await ratelimit.check(
        "room.guest", str(me.customer_id), GUESTS_PER_DAY, 86400
    )  # đếm cả lần lỗi – chống dò SĐT, chống tạo rác (KV-5)
    if retry_after is not None:
        raise errors.guest_limit(GUESTS_PER_DAY, retry_after)
    now = datetime.now(UTC)
    room = await _room_for_newcomer(session, me, room_id, version, now)
    await _ensure_space(session, room)
    # Xét trình độ Host chọn trước khi tra SĐT: câu lỗi này không nói gì về hồ sơ (KV-7)
    if tiers.block_of_tier(room, guest.tier) is not None:
        raise errors.guest_tier(tiers.range_text(room))
    by = actor(me, await members.room_people(session, {me.customer_id}))
    customer_id = await members.add_guest_by_host(session, by, guest)
    person = (await members.room_people(session, {customer_id}))[customer_id]
    if tiers.block_of(room, person) is not None:  # trình độ trong hồ sơ có sẵn: không nói ra
        raise members.ask_desk()
    phone = members.normalize_phone(guest.phone)
    return await _seat(session, me, room, customer_id, now, phone=phone)


async def _room_of_booking(session: AsyncSession, code: str) -> PlayRoom | None:
    return await session.scalar(select(PlayRoom).where(PlayRoom.booking_code == code))


def _tell_opened(session: AsyncSession, room: PlayRoom) -> None:
    text = f"Sân đã mở phòng {room_label(room)}, bạn là Host."
    _notify(session, room, room.host_customer_id, "room.host_assigned", text)


async def _give_host_account(session: AsyncSession, by: Manager, room_id: int) -> PlayRoom:
    """Host là **người đặt sân** mà chưa có tài khoản (KV-16, KV-20) thì tạo, để phòng hiện với hội
    viên. Host đã có tài khoản, đang Ngừng, hoặc không đặt sân này -> không đổi gì: số của người
    không đặt sân có thể do Host trước gõ vào, tạo tài khoản là giao số đó cho Host trước.
    Khóa phòng trước: bấm hai lần thì lần sau thấy Host đã có tài khoản."""
    room = await lock_room(session, room_id)
    host = room.host_customer_id
    person = (await members.room_people(session, {host})).get(host)
    if person is None or not await without_account(session, [person]):
        return room
    if not await booked_by(session, [room], host):
        return room
    await members.ensure_booker(session, by.audit_actor, person.full_name, person.phone)
    if await eligible(session, {host}):
        _tell_opened(session, room)
    await session.flush()
    return room


async def open_room(session: AsyncSession, by: Manager, code: str) -> PlayRoom:
    """Mở phòng cho lượt đặt online mà người đặt chưa là hội viên (KV-15): người đặt thành hội viên
    có tài khoản rồi làm Host, cùng một transaction. Đã có phòng -> trả phòng đó; Host là người
    đặt sân mà chưa có tài khoản thì tạo (KV-16).

    Các khối khác của cùng khách có phòng ở lượt job kế tiếp, như khi khách tự đăng ký."""
    sources = await engine.room_sources(session, [code])  # không gồm booking đã hủy
    if not sources:
        if await engine.cancelled_booking_codes(session, [code]):
            raise errors.booking_cancelled()
        raise errors.booking_not_found()
    [src] = sources
    if src.end_at <= datetime.now(UTC):
        raise errors.booking_ended()
    room = await _room_of_booking(session, code)
    if room is not None:
        return await _give_host_account(session, by, room.id)
    if src.customer_ref.startswith(members.PHONE_REF):
        phone = src.customer_ref.removeprefix(members.PHONE_REF)
        await members.ensure_booker(session, by.audit_actor, src.customer_name, phone)
    created = await ensure_rooms(session, sources)
    room = await _room_of_booking(session, code)
    if room is None:  # vừa hết giờ trong lúc xử lý
        raise errors.booking_ended()
    if not created:  # job / người khác vừa tạo xong
        return room
    host = room.host_customer_id
    people = await members.room_people(session, {host})
    if await eligible(session, {host}):
        _tell_opened(session, room)
    change = audit_change("Host", None, name_of(people, host))
    await audit_room(session, by, "room.opened", room, [change], customer_id=host)
    await session.flush()
    return room


__all__ = [
    "add_guest",
    "add_guest_by_host",
    "add_member",
    "answer_invite",
    "cancel_join",
    "decide_join",
    "invite",
    "kick",
    "leave",
    "open_room",
    "request_join",
    "transfer_host",
]
