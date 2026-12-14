"""``GET /booking/orders/{mã đơn}/items``: mọi khối của một đơn trong một lần gọi – từng khối y hệt
``GET /booking/items/{mã con}``, cùng quyền ``booking.item.view``; số câu SQL không theo số khối.
"""

from app.core.db import SessionLocal
from app.modules.auth.models import RolePermission
from tests.conftest import idem
from tests.helpers_booking import BK, FD, book_order, new_court, safe_hour, temp, today
from tests.qa_queries import count_statements
from tests.test_front_desk_booking import move

PERM = "booking.item.view"


async def order_items(client, order_code: str):
    return await client.get(f"{BK}/orders/{order_code}/items")


async def new_order(client, courts: list[dict], hour: int) -> dict:
    r = await book_order(client, [(c["code"], hour, hour + 1) for c in courts], temp())
    assert r.status_code == 201, r.text
    return r.json()


async def test_same_content_as_reading_each_item(admin, staff):
    """Đơn 4 khối đủ kiểu: đã thu, đổi sân 2 lần, đã hủy, chưa thu."""
    hour = await safe_hour()
    courts = [await new_court(admin) for _ in range(6)]
    order = await new_order(staff, courts[:4], hour)
    paid, moved, cancelled, _ = order["bookings"]
    for b in (paid, cancelled):
        r = await staff.post(
            f"{BK}/items/{b['code']}/collect",
            json={"method": "cash", "version": b["version"]},
            headers=idem(),
        )
        assert r.status_code == 200, r.text
    for target in courts[4:]:
        current = (await staff.get(f"{BK}/items/{moved['code']}")).json()
        r = await move(staff, moved["code"], target["code"], current["version"])
        assert r.status_code == 200, r.text
    cancelled = (await admin.get(f"{BK}/items/{cancelled['code']}")).json()
    r = await admin.post(
        f"{FD}/items/{cancelled['code']}/cancel",
        json={"reason": "Sân hỏng", "version": cancelled["version"], "refund_confirmed": True},
        headers=idem(),
    )
    assert r.status_code == 200, r.text

    codes = [b["code"] for b in order["bookings"]]
    for client in (admin, staff):  # thao tác được phép khác nhau theo người xem
        one_by_one = [(await client.get(f"{BK}/items/{c}")).json() for c in codes]
        r = await order_items(client, order["order_code"])
        assert r.status_code == 200, r.text
        assert r.json() == one_by_one
    assert len(one_by_one[1]["moves"]) == 2

    # Mã gõ thường / có khoảng trắng như các đường dẫn khác
    r = await order_items(admin, f" {order['order_code'].lower()}")
    assert [i["code"] for i in r.json()] == codes


async def test_query_count_does_not_grow_with_blocks(admin):
    hour = await safe_hour()
    courts = [await new_court(admin) for _ in range(10)]
    small = await new_order(admin, courts[:2], hour)
    big = await new_order(admin, courts[2:9], hour)
    r = await move(admin, big["bookings"][0]["code"], courts[9]["code"], 1)
    assert r.status_code == 200, r.text
    r = await move(admin, small["bookings"][0]["code"], courts[2]["code"], 1)
    assert r.status_code == 200, r.text
    counts = {}
    for order in (small, big):
        with count_statements() as n:
            r = await order_items(admin, order["order_code"])
        assert r.status_code == 200 and len(r.json()) == len(order["bookings"])
        counts[len(order["bookings"])] = n[0]
    assert counts[2] == counts[7]


async def test_permission_and_unknown_code(admin, staff, customer, anon):
    hour = await safe_hour()
    order = await new_order(admin, [await new_court(admin), await new_court(admin)], hour)
    code = order["order_code"]
    assert (await order_items(anon, code)).status_code == 401
    assert (await order_items(customer, code)).status_code == 403
    async with SessionLocal() as s:
        row = await s.get(RolePermission, ("staff", PERM))
        await s.delete(row)
        await s.commit()
    try:
        assert (await order_items(staff, code)).status_code == 403
        assert (await staff.get(f"{BK}/items/{order['bookings'][0]['code']}")).status_code == 403
    finally:
        async with SessionLocal() as s:
            s.add(RolePermission(role="staff", perm=PERM))
            await s.commit()

    # Chỉ nhận mã đơn: mã con đã có /items/{code}
    for other in (order["bookings"][0]["code"], f"BK-{today():%Y%m%d}-999", "x"):
        r = await order_items(admin, other)
        assert r.status_code == 404 and r.json()["detail"]["code"] == "E-BOOK-3"
