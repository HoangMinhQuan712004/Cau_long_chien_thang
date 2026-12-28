"""Đặt quầy có khung vừa hết giờ (E-004): câu lỗi nêu sân + phần đã qua, không cần DB (phiên giả).

Chạy riêng: ``pytest --noconftest tests/test_counter_past_slot.py``. Luồng API thật có DB:
``test_front_desk_booking.py::test_counter_booking_past_slot_names_court_and_hours``.
"""

from datetime import date, datetime
from types import SimpleNamespace

import pytest

from app.core.config import settings
from app.core.errors import AppError
from app.modules.booking_engine import booking_service as service
from app.modules.booking_engine.common import PAST_SLOT, Ctx
from app.modules.booking_engine.dto import Actor, CounterOrderIn
from tests.stub_session import StubSession

DAY = date(2026, 12, 28)


class PassedTimeCheck(Exception):
    """Đơn đã qua hết bước kiểm giờ (tới bước dọn giữ chỗ trong DB)."""


@pytest.fixture
def order(monkeypatch):
    """``await order(blocks, hour, minute)``: đặt quầy lúc ``hour:minute`` ngày ``DAY``."""

    async def place(blocks: list[tuple[str, int, int]], hour: int, minute: int, day: date = DAY):
        now = datetime(DAY.year, DAY.month, DAY.day, hour, minute, tzinfo=settings.tz)
        ctx = Ctx(tenant=SimpleNamespace(settings={}), tz=settings.tz, now=now, today=DAY)

        async def context(_session, _tenant_id):
            return ctx

        async def resource(_session, _tenant_id, code):
            return SimpleNamespace(id=1, code=code, name=f"Tên {code}", sort_order=1)

        async def price(*_args):
            return None, []

        async def release(*_args):
            raise PassedTimeCheck

        monkeypatch.setattr(service, "context", context)
        monkeypatch.setattr(service, "_resource_by_code", resource)
        monkeypatch.setattr(service, "price_slots", price)
        monkeypatch.setattr(service, "release_slots", release)
        data = CounterOrderIn(
            date=day,
            blocks=[{"resource_code": c, "start_hour": a, "end_hour": b} for c, a, b in blocks],
        )
        await service.create_counter_order(
            StubSession(), 1, Actor(type="admin", id=1, label="Admin"), data, customer=None
        )

    return place


async def refused(order, *args, **kwargs) -> AppError:
    with pytest.raises(AppError) as e:
        await order(*args, **kwargs)
    assert (e.value.code, e.value.status_code) == ("E-004", 422)
    return e.value


async def test_names_every_court_with_its_past_part(order):
    e = await refused(order, [("S04", 16, 22), ("S05", 16, 22)], 17, 1)
    assert e.message == "Không thể đặt khung giờ đã qua: S04 16:00–17:00, S05 16:00–17:00."


async def test_only_the_past_blocks_are_named(order):
    e = await refused(order, [("S01", 17, 19), ("S02", 14, 16), ("S03", 15, 18)], 17, 0)
    assert e.message == "Không thể đặt khung giờ đã qua: S02 14:00–16:00, S03 15:00–17:00."


@pytest.mark.parametrize(("hour", "minute"), [(16, 0), (16, 59)])
async def test_ongoing_slot_is_still_sold(order, hour, minute):
    with pytest.raises(PassedTimeCheck):
        await order([("S04", 16, 22)], hour, minute)


async def test_slot_closes_exactly_when_it_ends(order):
    e = await refused(order, [("S04", 16, 22)], 17, 0)
    assert "S04 16:00–17:00" in e.message
    with pytest.raises(PassedTimeCheck):
        await order([("S04", 17, 22)], 17, 0)


async def test_last_hour_before_midnight_is_sold(order):
    with pytest.raises(PassedTimeCheck):
        await order([("S04", 23, 24)], 23, 59)


async def test_past_day_keeps_the_general_message(order):
    e = await refused(order, [("S04", 16, 22)], 9, 0, day=date(2026, 12, 27))
    assert e.message == PAST_SLOT
