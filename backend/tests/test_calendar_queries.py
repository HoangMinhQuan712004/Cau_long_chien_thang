"""Lịch khách dựng từ dữ liệu lịch quầy đã đọc: không đọc lại sân, giờ, giá."""

from datetime import date

from app.core.db import SessionLocal
from app.modules.booking_engine.booking_service import calendar
from app.modules.booking_engine.online_service import public_calendar
from app.modules.booking_engine.tenant import current_tenant_id
from tests.helpers_web import tomorrow
from tests.qa_queries import count_statements


async def _queries(fn) -> int:
    async with SessionLocal() as s:
        with count_statements() as n:
            await fn(s)
    return n[0]


async def test_public_calendar_reads_nothing_twice(admin):
    tenant_id = current_tenant_id()
    day: date = tomorrow()
    counter = await _queries(lambda s: calendar(s, tenant_id, day, False, False))
    public = await _queries(lambda s: public_calendar(s, tenant_id, day))
    assert public == counter
