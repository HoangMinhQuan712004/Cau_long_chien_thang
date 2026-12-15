"""Ngăn chi tiết sân: danh sách lịch có tìm / lọc / phân trang (người dùng 15/12)."""

import uuid
from datetime import datetime, time, timedelta

from sqlalchemy import update

from app.core.config import settings
from app.core.db import SessionLocal
from app.modules.booking_engine.models import Booking
from app.modules.booking_engine.testing import make_allocation
from tests.test_booking_engine_config import (  # noqa: F401  (fixture dọn booking giả)
    BK,
    cleanup_fake_bookings,
    create_resource,
    today,
)


async def _booking(code: str, day_offset: int, name: str, phone: str, status: str) -> str:
    owner = f"BK-TEST-{uuid.uuid4().hex[:8].upper()}"
    start = datetime.combine(today() + timedelta(days=day_offset), time(10), settings.tz)
    async with SessionLocal() as s:
        await make_allocation(s, code, start, start + timedelta(hours=1), owner_code=owner)
        # Đã thanh toán phải có phương thức + lúc trả (ràng buộc paid_has_method)
        paid = {"payment_method": "cash", "paid_at": start} if status == "paid" else {}
        await s.execute(
            update(Booking)
            .where(Booking.code == owner)
            .values(customer_name=name, customer_phone=phone, payment_status=status, **paid)
        )
        await s.commit()
    return owner


async def test_court_slots_search_filter_and_pages(admin):
    res = await create_resource(admin, open_time="00:00", close_time="24:00", peak_bands=[])
    code = res["code"]
    an = await _booking(code, -3, "Nguyễn Văn An", "0911222333", "paid")
    binh = await _booking(code, -2, "Trần Bình", "0988777666", "unpaid")
    cuong = await _booking(code, -1, "Lê Cường", "0911555444", "paid")
    later = await _booking(code, 2, "Phạm Dũng", "0900111222", "unpaid")

    async def slots(**query) -> dict:
        r = await admin.get(f"{BK}/resources/{code}/slots", params=query)
        assert r.status_code == 200, r.text
        return r.json()

    past = await slots()
    assert past["total"] == 3
    assert [i["code"] for i in past["items"]] == [cuong, binh, an]  # mới nhất trước
    upcoming = await slots(when="upcoming")
    assert [i["code"] for i in upcoming["items"]] == [later]

    # Tìm theo tên (không phân biệt hoa thường), mã booking, SĐT – SĐT không bao giờ trả ra
    assert [i["code"] for i in (await slots(q="bình"))["items"]] == [binh]
    assert [i["code"] for i in (await slots(q=an.lower()))["items"]] == [an]
    by_phone = await slots(q="0911 555")
    assert [i["code"] for i in by_phone["items"]] == [cuong]
    assert "0911555444" not in str(by_phone)

    # Lọc trạng thái tiền / khoảng ngày chơi
    assert [i["code"] for i in (await slots(status="paid"))["items"]] == [cuong, an]
    assert (await slots(status="session"))["total"] == 0
    two_days = await slots(
        date_from=(today() - timedelta(days=3)).isoformat(),
        date_to=(today() - timedelta(days=2)).isoformat(),
    )
    assert [i["code"] for i in two_days["items"]] == [binh, an]

    # Trang: total vẫn là cả bộ lọc
    page = await slots(limit=2, offset=2)
    assert page["total"] == 3 and [i["code"] for i in page["items"]] == [an]


async def test_court_slots_need_a_login_and_a_known_court(admin, anon):
    res = await create_resource(admin)
    assert (await anon.get(f"{BK}/resources/{res['code']}/slots")).status_code == 401
    assert (await admin.get(f"{BK}/resources/NO-SUCH/slots")).status_code == 404
    bad = await admin.get(f"{BK}/resources/{res['code']}/slots", params={"status": "nope"})
    assert bad.status_code == 422
