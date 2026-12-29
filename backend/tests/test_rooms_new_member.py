"""Khách mới đăng ký xong thì có phòng cho lượt đã đặt online lúc chưa có hồ sơ.

Đi đúng đường thật: đặt online (OTP) -> tiền về -> worker phát sự kiện -> đăng ký 2 bước -> job mỗi
phút. Booking loại này lưu ``customer_ref = "phone:<sđt>"``.
"""

import asyncio
from contextlib import AsyncExitStack
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import delete, select, update

from app.core import events
from app.core.db import SessionLocal
from app.modules.auth.models import User
from app.modules.booking_engine import api as engine
from app.modules.booking_engine.models import Booking, OutboxEvent
from app.modules.member_area import handlers as _member_area  # noqa: F401  (đăng ký handler)
from app.modules.member_inbox.models import MemberNotification
from app.modules.members import api as members
from app.modules.members import handlers as _members  # noqa: F401
from app.modules.members.models import Customer
from app.modules.play_rooms import handlers as _play_rooms  # noqa: F401
from app.modules.play_rooms import lifecycle
from app.modules.play_rooms.models import PlayRoom, PlayRoomMember
from tests import test_customer_accounts as accounts
from tests.conftest import API, age_otp_codes, idem, new_registered, unique_phone
from tests.helpers_booking import new_court, today
from tests.helpers_web import checkout, simulate

MA = f"{API}/member-area"

fake_google = accounts.fake_google


@pytest.fixture
async def sign_up():
    """``await sign_up(phone)`` -> client vừa đăng ký 2 bước bằng SĐT đó. Dọn tài khoản khi xong."""
    phones: list[str] = []
    async with AsyncExitStack() as stack:

        async def make(phone: str):
            phones.append(phone)
            return await stack.enter_async_context(new_registered(phone, "Khách Mới"))

        yield make
    async with SessionLocal() as s:
        await s.execute(delete(User).where(User.phone.in_(phones)))
        await s.commit()


async def publish(event_type: str, **match: str) -> None:
    """Worker phát các sự kiện outbox của đúng đơn / khối này, theo thứ tự ghi."""
    async with SessionLocal() as s:
        rows = [
            r
            for r in await s.scalars(
                select(OutboxEvent)
                .where(OutboxEvent.event_type == event_type)
                .order_by(OutboxEvent.id)
            )
            if all(r.payload.get(k) == v for k, v in match.items())
        ]
    assert rows, f"no {event_type} event"
    for row in rows:
        await events.publish(event_type, {**row.payload, "event_id": row.id})


async def tick() -> None:
    async with SessionLocal() as s:
        await lifecycle.tick(s)


async def guest_books(anon, admin, phone: str, day: date, hours=(9,)) -> list[str]:
    """Khách chưa có hồ sơ đặt online, tiền về, worker xử lý xong -> mã các khối."""
    court = await new_court(admin)
    r = await checkout(anon, [(court["code"], h) for h in hours], day, phone)
    assert r.status_code == 201, r.text
    body = r.json()
    assert await simulate(admin, body["pay_ref"], body["amount"]) == "applied"
    await publish("booking.created", order_code=body["order_code"])
    await publish("booking.online_paid", order_code=body["order_code"])
    async with SessionLocal() as s:
        rows = list(
            await s.scalars(
                select(Booking)
                .where(Booking.code.startswith(body["order_code"] + "-"))
                .order_by(Booking.code)
            )
        )
    assert {b.customer_ref for b in rows} == {f"phone:{phone}"}
    return [b.code for b in rows]


async def rooms_of(codes: list[str]) -> list[PlayRoom]:
    async with SessionLocal() as s:
        return list(
            await s.scalars(
                select(PlayRoom)
                .where(PlayRoom.booking_code.in_(codes))
                .order_by(PlayRoom.booking_code)
            )
        )


async def customer_id(phone: str) -> int:
    async with SessionLocal() as s:
        return await s.scalar(select(Customer.id).where(Customer.phone == phone))


async def test_room_appears_after_guest_registers(anon, admin, sign_up):
    phone = unique_phone()
    [code] = await guest_books(anon, admin, phone, today() + timedelta(days=1))
    await tick()

    client = await sign_up(phone)
    await tick()

    [room] = await rooms_of([code])
    host = await customer_id(phone)
    assert room.host_customer_id == host and room.status == "open"
    async with SessionLocal() as s:
        seats = list(
            await s.scalars(select(PlayRoomMember).where(PlayRoomMember.room_id == room.id))
        )
    assert [(m.customer_id, m.queue_state) for m in seats] == [(host, "waiting")]
    r = await client.get(f"{MA}/rooms/by-booking/{code}")
    assert r.status_code == 200, r.text
    detail = (await client.get(f"{MA}/rooms/{r.json()['room_id']}")).json()
    assert detail["my_role"] == "host"


async def test_booking_days_ahead_gets_room_at_next_tick(anon, admin, sign_up):
    """Job bù chỉ quét hôm nay + ngày mai; khách mới không phải chờ tới sát ngày."""
    phone = unique_phone()
    codes = await guest_books(anon, admin, phone, today() + timedelta(days=5))
    await sign_up(phone)
    await tick()
    [room] = await rooms_of(codes)
    assert room.host_customer_id == await customer_id(phone)


async def test_every_block_of_the_order_gets_its_room(anon, admin, sign_up):
    phone = unique_phone()
    codes = await guest_books(anon, admin, phone, today() + timedelta(days=5), hours=(9, 11, 14))
    assert len(codes) == 3
    await sign_up(phone)
    await tick()
    rooms = await rooms_of(codes)
    assert [r.booking_code for r in rooms] == codes
    assert {r.host_customer_id for r in rooms} == {await customer_id(phone)}


async def cancel(admin, code: str) -> None:
    r = await admin.post(
        f"{API}/front-desk/items/{code}/cancel",
        json={"reason": "Khách báo bận", "version": 1, "refund_confirmed": True},
        headers=idem(),
    )
    assert r.status_code == 200, r.text
    await publish("booking.cancelled", code=code)


async def test_cancelled_block_gets_no_room(anon, admin, sign_up):
    phone = unique_phone()
    kept, gone = await guest_books(anon, admin, phone, today() + timedelta(days=2), hours=(9, 11))
    await cancel(admin, gone)
    await sign_up(phone)
    await tick()
    assert [r.booking_code for r in await rooms_of([kept, gone])] == [kept]


async def end_play(code: str) -> None:
    """Buổi chơi vừa hết giờ, hôm nay."""
    ended = datetime.now(UTC) - timedelta(minutes=1)
    async with SessionLocal() as s:
        await s.execute(
            update(Booking)
            .where(Booking.code == code)
            .values(play_date=today(), start_at=ended - timedelta(hours=1), end_at=ended)
        )
        await s.commit()


async def test_play_that_ended_before_sign_up_gets_no_room(anon, admin, sign_up):
    """Job chạy cả lúc buổi chưa qua mà khách chưa đăng ký: không được để sẵn phòng."""
    phone = unique_phone()
    kept, past = await guest_books(anon, admin, phone, today() + timedelta(days=1), hours=(9, 11))
    await tick()
    await end_play(past)
    await sign_up(phone)
    await tick()
    assert [r.booking_code for r in await rooms_of([kept, past])] == [kept]


async def test_late_event_for_ended_play_makes_no_room(anon, admin, sign_up):
    """Worker dừng rồi chạy lại: sự kiện tới sau khi buổi đã qua và khách đã đăng ký."""
    phone = unique_phone()
    [code] = await guest_books(anon, admin, phone, today() + timedelta(days=1))
    await end_play(code)
    await sign_up(phone)
    await publish("booking.created", code=code)
    assert await rooms_of([code]) == []


async def test_google_account_that_verifies_the_phone_gets_the_room(anon, admin):
    phone = unique_phone()
    [code] = await guest_books(anon, admin, phone, today() + timedelta(days=5))
    async with accounts.google_customer() as client:
        await tick()
        assert await rooms_of([code]) == []  # đăng nhập Google chưa đủ, phải xác minh số
        await age_otp_codes(phone)
        otp = await accounts.phone_code(client, phone)
        r = await client.post(f"{API}/auth/phone/verify", json={"phone": phone, "otp": otp})
        assert r.status_code == 200, r.text
        await tick()
        r = await client.get(f"{MA}/rooms/by-booking/{code}")
        assert r.status_code == 200, r.text
    [room] = await rooms_of([code])
    assert room.host_customer_id == await customer_id(phone)


async def test_event_and_jobs_together_make_one_room(anon, admin, sign_up):
    phone = unique_phone()
    [code] = await guest_books(anon, admin, phone, today() + timedelta(days=1))
    await sign_up(phone)
    await asyncio.gather(tick(), tick(), publish("booking.created", code=code))
    await tick()
    [room] = await rooms_of([code])
    async with SessionLocal() as s:
        seats = list(
            await s.scalars(select(PlayRoomMember).where(PlayRoomMember.room_id == room.id))
        )
    assert len(seats) == 1


async def test_guest_who_never_registers_has_no_room(anon, admin):
    """Hồ sơ tạm (tạo khi tiền về) chưa đủ, trừ khi Admin bấm mở phòng."""
    phone, day = unique_phone(), today() + timedelta(days=1)
    codes = await guest_books(anon, admin, phone, day)
    assert await customer_id(phone) is not None
    await tick()
    assert await rooms_of(codes) == []
    r = await admin.get(f"{API}/play-rooms/admin/day", params={"date": day.isoformat()})
    assert r.status_code == 200
    shown = [m["booking_code"] for c in r.json()["courts"] for m in c["rooms"]]
    assert codes[0] not in shown  # chỉ nằm ở ``bookings_without_room`` để mở phòng (KV-15)


async def test_registering_while_payment_is_pending_gets_room_from_the_event(anon, admin, sign_up):
    phone = unique_phone()
    court = await new_court(admin)
    r = await checkout(anon, [(court["code"], 9)], today() + timedelta(days=5), phone)
    body = r.json()
    await sign_up(phone)
    assert await simulate(admin, body["pay_ref"], body["amount"]) == "applied"
    await publish("booking.created", order_code=body["order_code"])
    [room] = await rooms_of([f"{body['order_code']}-01"])
    assert room.host_customer_id == await customer_id(phone)


async def notified(phone: str) -> list[str]:
    owner = await customer_id(phone)
    async with SessionLocal() as s:
        return list(
            await s.scalars(
                select(MemberNotification.kind).where(MemberNotification.customer_id == owner)
            )
        )


async def test_cancel_after_sign_up_closes_room_and_tells_owner_once(anon, admin, sign_up):
    phone = unique_phone()
    [code] = await guest_books(anon, admin, phone, today() + timedelta(days=5))
    await sign_up(phone)
    await tick()
    await cancel(admin, code)
    await tick()
    [room] = await rooms_of([code])
    assert room.status == "closed"
    assert await notified(phone) == ["booking.cancelled"]


async def test_cancel_while_the_room_is_being_made_is_closed_by_the_job(anon, admin, sign_up):
    """Job đã đọc booking, Admin hủy (sự kiện hủy chưa thấy phòng), rồi job mới ghi phòng."""
    phone = unique_phone()
    [code] = await guest_books(anon, admin, phone, today() + timedelta(days=5))
    client = await sign_up(phone)
    async with SessionLocal() as s:
        sources = await engine.room_sources(s, [code])
    await cancel(admin, code)
    async with SessionLocal() as s:
        assert await lifecycle.ensure_rooms(s, sources) == 1
        await s.commit()
    [room] = await rooms_of([code])
    assert room.status == "open"
    assert (await client.get(f"{MA}/rooms/by-booking/{code}")).status_code == 404

    await tick()
    [room] = await rooms_of([code])
    assert room.status == "closed"
    assert await notified(phone) == ["booking.cancelled"]


async def test_room_goes_to_whoever_holds_the_phone_now(anon, admin, sign_up):
    """Số đổi chủ: cùng nghĩa với ``booking_refs`` – người đang giữ số thấy đơn thì cũng là Host."""
    phone = unique_phone()
    [code] = await guest_books(anon, admin, phone, today() + timedelta(days=5))
    before = await customer_id(phone)
    async with SessionLocal() as s:
        await s.execute(update(Customer).where(Customer.id == before).values(phone=unique_phone()))
        await s.commit()
    await sign_up(phone)
    await tick()
    now = await customer_id(phone)
    [room] = await rooms_of([code])
    assert now != before and room.host_customer_id == now
    async with SessionLocal() as s:
        assert f"phone:{phone}" in await members.booking_refs_of(s, now)
        assert f"phone:{phone}" not in await members.booking_refs_of(s, before)
