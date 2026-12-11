"""Ân hạn 60 giây nhận tiền báo trễ: thao tác đặt chỉ đóng lượt quá hạn **chồng** chỗ đang đặt.

A giữ chỗ, quá hạn 30 giây (worker chưa đóng vì còn ân hạn) rồi tiền về:
- người khác đặt chỗ khác (sân / giờ / sự kiện khác) -> A vẫn được nhận (``applied``);
- người khác lấy đúng chỗ của A -> người đó đặt được, A cần hoàn (``refund_needed``).
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.core.db import SessionLocal
from app.modules.booking_engine.api import expire_holds
from app.modules.booking_engine.dto import MOVE_REASONS
from app.modules.booking_engine.models import Booking, Checkout, Ticket
from app.modules.payments.models import BankTransaction
from tests.conftest import API, idem
from tests.helpers_booking import BK, book, new_court, safe_hour, temp, today
from tests.helpers_web import checkout, sepay_payload, simulate, tomorrow, webhook
from tests.test_online_payments import drain_outbox, shift_expiry
from tests.test_recurring import body as recurring_body
from tests.test_ticket_online import buy, new_event

FD = f"{API}/front-desk"
LATE = 30  # giây quá hạn: trong ân hạn 60 giây


async def late_court(anon, court: dict, hours, day=None) -> dict:
    """Lượt giữ sân của A vừa quá hạn, còn trong ân hạn."""
    r = await checkout(anon, [(court["code"], h) for h in hours], day=day)
    assert r.status_code == 201, r.text
    await shift_expiry(r.json()["pay_ref"], LATE)
    return r.json()


async def late_ticket(anon, event: dict, seats: int = 1) -> dict:
    """Lượt mua vé của A vừa quá hạn, còn trong ân hạn."""
    r = await buy(anon, event["code"], seats)
    assert r.status_code == 201, r.text
    await shift_expiry(r.json()["pay_ref"], LATE)
    return r.json()


async def pay(admin, co: dict) -> str:
    return await simulate(admin, co["pay_ref"], co["amount"])


async def bookings_of(co: dict) -> int:
    async with SessionLocal() as s:
        return await s.scalar(
            select(func.count())
            .select_from(Booking)
            .join(Checkout, Checkout.id == Booking.checkout_id)
            .where(Checkout.pay_ref == co["pay_ref"])
        )


async def new_session(admin, codes: list[str], hours, day=None, capacity: int = 8):
    return await admin.post(
        f"{BK}/sessions",
        json={
            "resource_codes": codes,
            "date": (day or tomorrow()).isoformat(),
            "start_hour": hours[0],
            "end_hour": hours[1],
            "name": "Sự kiện",
            "capacity": capacity,
            "ticket_price": 50_000,
        },
        headers=idem(),
    )


async def register_ticket(client, code: str):
    return await client.post(
        f"{FD}/sessions/{code}/tickets/batch", json={"customers": [temp()]}, headers=idem()
    )


async def recurring(client, court: dict, start, end, hours):
    data = {**recurring_body(court, start, end, hours=hours), "customer": temp()}
    return await client.post(f"{FD}/recurring", json=data, headers=idem())


# ------------------------------------------------------- người khác đặt chỗ KHÁC -> A vẫn được nhận


async def _online_other_court(anon, admin, staff, court):
    other = await new_court(admin)
    return await checkout(anon, [(other["code"], 18)])


async def _online_other_hour(anon, admin, staff, court):
    return await checkout(anon, [(court["code"], 10)])


async def _online_other_day(anon, admin, staff, court):
    return await checkout(anon, [(court["code"], 18)], day=tomorrow() + timedelta(days=1))


async def _counter_other_court(anon, admin, staff, court):
    other = await new_court(admin)
    return await book(staff, other["code"], await safe_hour())


async def _event_other_court(anon, admin, staff, court):
    other = await new_court(admin)
    return await new_session(admin, [other["code"]], (18, 20))


async def _recurring_other_hour(anon, admin, staff, court):
    return await recurring(admin, court, tomorrow(), tomorrow(), (8, 9))


async def _buy_ticket(anon, admin, staff, court):
    return await buy(anon, (await new_event(admin))["code"])


async def _counter_ticket(anon, admin, staff, court):
    hour = await safe_hour()
    event = await new_event(admin, day=today(), hours=(hour, hour + 1))
    return await register_ticket(staff, event["code"])


Action = Callable[..., Awaitable]
ELSEWHERE: list[Action] = [
    _online_other_court,
    _online_other_hour,
    _online_other_day,
    _counter_other_court,
    _event_other_court,
    _recurring_other_hour,
    _buy_ticket,
    _counter_ticket,
]


@pytest.mark.parametrize("action", ELSEWHERE, ids=lambda f: f.__name__.lstrip("_"))
async def test_booking_elsewhere_keeps_late_payment(anon, admin, staff, action):
    court = await new_court(admin)
    co = await late_court(anon, court, (18, 19))
    r = await action(anon, admin, staff, court)
    assert r.status_code == 201, r.text
    assert await pay(admin, co) == "applied"
    assert await bookings_of(co) == 1


async def test_adjacent_range_is_not_overlap(anon, admin):
    """``[start, end)``: 18–19h và 17–18h / 19–20h không chồng nhau."""
    court = await new_court(admin)
    co = await late_court(anon, court, (18,))
    for hour in (17, 19):
        assert (await checkout(anon, [(court["code"], hour)])).status_code == 201
    assert await pay(admin, co) == "applied"


# ------------------------------------------------- người khác lấy ĐÚNG chỗ của A -> A cần hoàn tiền


async def test_online_same_slot_takes_over(anon, admin):
    court = await new_court(admin)
    co = await late_court(anon, court, (18, 19))
    assert (await checkout(anon, [(court["code"], 18), (court["code"], 19)])).status_code == 201
    assert await pay(admin, co) == "refund_needed"
    assert await bookings_of(co) == 0


async def test_counter_same_slot_takes_over(anon, admin, staff):
    court, hour = await new_court(admin), await safe_hour()
    co = await late_court(anon, court, (hour,), day=today())
    assert (await book(staff, court["code"], hour)).status_code == 201
    assert await pay(admin, co) == "refund_needed"


async def test_partial_overlap_takes_over_and_flags_money_already_paid(anon, admin):
    """A 18–20h, người mới 19–21h. Tiền A đã trả một phần -> cần hoàn (``checkout.expired``)."""
    court = await new_court(admin)
    co = await late_court(anon, court, (18, 19))
    assert await simulate(admin, co["pay_ref"], 10_000) == "partial"
    assert (await checkout(anon, [(court["code"], 19), (court["code"], 20)])).status_code == 201
    await drain_outbox()
    async with SessionLocal() as s:
        paid = await s.scalar(
            select(BankTransaction).where(BankTransaction.pay_ref == co["pay_ref"])
        )
    assert (paid.outcome, paid.refund_amount) == ("refund_needed", 10_000)
    assert await pay(admin, co) == "refund_needed"
    # Cả lượt của A bị đóng: 18h (không ai lấy) cũng trống lại
    assert (await checkout(anon, [(court["code"], 18)])).status_code == 201


async def test_one_order_takes_over_several_late_holds(anon, admin):
    a, b = await new_court(admin), await new_court(admin)
    late = [await late_court(anon, a, (18,)), await late_court(anon, b, (20,))]
    assert (await checkout(anon, [(a["code"], 18), (b["code"], 20)])).status_code == 201
    assert [await pay(admin, co) for co in late] == ["refund_needed", "refund_needed"]


async def test_multi_court_event_takes_over_only_overlapping_hold(anon, admin):
    a, b, c = [await new_court(admin) for _ in range(3)]
    hit = await late_court(anon, b, (19,))
    miss = await late_court(anon, c, (19,))
    r = await new_session(admin, [a["code"], b["code"]], (18, 21))
    assert r.status_code == 201, r.text
    assert await pay(admin, hit) == "refund_needed"
    assert await pay(admin, miss) == "applied"


async def test_recurring_takes_over_a_later_session(anon, admin):
    """Lượt quá hạn chồng buổi thứ hai của đợt định kỳ."""
    court, start = await new_court(admin), tomorrow()
    second = start + timedelta(days=1)
    co = await late_court(anon, court, (19,), day=second)
    r = await recurring(admin, court, start, second, (18, 20))
    assert r.status_code == 201, r.text
    assert await pay(admin, co) == "refund_needed"


async def test_move_into_late_hold(anon, admin, staff):
    """Đổi sân vào khung của lượt quá hạn: lịch báo trống thì phải đổi được."""
    src, dst, hour = await new_court(admin), await new_court(admin), await safe_hour()
    booking = (await book(staff, src["code"], hour)).json()
    co = await late_court(anon, dst, (hour,), day=today())
    r = await staff.post(
        f"{BK}/items/{booking['code']}/move",
        json={
            "resource_code": dst["code"],
            "version": booking["version"],
            "reason": MOVE_REASONS[0],
        },
        headers=idem(),
    )
    assert r.status_code == 200, r.text
    assert await pay(admin, co) == "refund_needed"


async def test_payment_and_takeover_race_has_one_winner(anon, admin):
    """Webhook của A và người mới lấy khung A cùng lúc: đúng một bên được khung."""
    for _ in range(5):
        court = await new_court(admin)
        co = await late_court(anon, court, (18,))
        _, r = await asyncio.gather(
            webhook(anon, sepay_payload(co["pay_ref"], co["amount"])),
            checkout(anon, [(court["code"], 18)]),
        )
        assert (await bookings_of(co), r.status_code) in {(1, 409), (0, 201)}, r.text


# ------------------------------------------------------------------ vé: cùng sự kiện mới nhả ghế


async def test_ticket_of_other_event_keeps_late_payment(anon, admin, staff):
    hour = await safe_hour()
    x = await new_event(admin, capacity=1)
    y = await new_event(admin)
    z = await new_event(admin, day=today(), hours=(hour, hour + 1))
    co = await late_ticket(anon, x)
    assert (await buy(anon, y["code"])).status_code == 201
    assert (await register_ticket(staff, z["code"])).status_code == 201
    assert (await checkout(anon, [((await new_court(admin))["code"], 18)])).status_code == 201
    assert await pay(admin, co) == "applied"
    async with SessionLocal() as s:
        n = await s.scalar(
            select(func.count())
            .select_from(Ticket)
            .join(Checkout, Checkout.id == Ticket.checkout_id)
            .where(Checkout.pay_ref == co["pay_ref"])
        )
    assert n == 1


async def test_last_seat_sold_online_after_hold_expired(anon, admin):
    x = await new_event(admin, capacity=1)
    co = await late_ticket(anon, x)
    assert (await buy(anon, x["code"])).status_code == 201
    assert await pay(admin, co) == "refund_needed"


async def test_last_seat_registered_at_counter_after_hold_expired(anon, admin, staff):
    hour = await safe_hour() + 1
    if hour > 22:
        pytest.skip("Cần một khung chưa bắt đầu trong hôm nay")
    x = await new_event(admin, day=today(), hours=(hour, hour + 1), capacity=1)
    co = await late_ticket(anon, x)
    r = await register_ticket(staff, x["code"])
    assert r.status_code == 201, r.text
    assert await pay(admin, co) == "refund_needed"


# ----------------------------------------------------------------- xóa / ngừng sân khi còn chờ tiền


async def _delete_court(admin, court):
    return await admin.delete(f"{BK}/resources/{court['code']}", headers=idem())


async def _deactivate_court(admin, court):
    return await admin.patch(
        f"{BK}/resources/{court['code']}",
        json={"version": court["version"], "is_active": False},
        headers=idem(),
    )


@pytest.mark.parametrize(
    ("close_court", "error"), [(_delete_court, "E-CFG-11"), (_deactivate_court, "E-CFG-4")]
)
async def test_court_cannot_close_while_late_payment_may_arrive(anon, admin, close_court, error):
    """Khung đã trống trên lịch nhưng tiền còn có thể về -> chưa xóa / ngừng sân được."""
    court = await new_court(admin)
    co = await late_court(anon, court, (18,))
    r = await close_court(admin, court)
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == error
    # Hết ân hạn, worker đóng lượt -> xóa / ngừng được
    await shift_expiry(co["pay_ref"], 90)
    async with SessionLocal() as s:
        await expire_holds(s)
        await s.commit()
    assert (await close_court(admin, court)).status_code in (200, 204)
    assert await pay(admin, co) == "refund_needed"
