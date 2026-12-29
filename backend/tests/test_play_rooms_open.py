"""KV-15 (mục 335): khách đặt online lúc chưa là hội viên thì chưa có phòng; người quản trị thấy
lượt đó ở Theo dõi sân và mở phòng: người đặt thành hội viên có tài khoản và là Host.
"""

import asyncio
import json
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, event, func, select, update

from app.core.db import SessionLocal, engine
from app.core.permissions import Perm
from app.modules.booking_engine.models import Booking
from app.modules.members.models import Customer
from app.modules.play_rooms.models import PlayRoomMember
from tests import test_play_rooms_admin as adm
from tests import test_rooms_new_member as online
from tests.conftest import API, _client, idem, last_audit_id, sign_in
from tests.helpers_booking import new_court, today
from tests.helpers_web import checkout, simulate
from tests.test_play_rooms import ROOMS, code_of
from tests.test_play_rooms_admin import (
    act,
    customer_of,
    done,
    logs_since,
    row_of,
    staff_perms,
    user_of,
    view,
)
from tests.test_rooms_new_member import cancel, end_play, guest_books, notified, rooms_of, tick

DAY = f"{API}/play-rooms/admin/day"
OPEN = f"{API}/play-rooms/admin/bookings"
phones, published, people = adm.phones, adm.published, adm.people
sign_up = online.sign_up


async def open_room(client, code: str, headers=None):
    return await client.post(f"{OPEN}/{code}/room", headers=headers or idem())


async def waiting(admin, day: date) -> dict[str, dict]:
    """Mã booking -> dòng "chưa có phòng" của ngày."""
    r = await admin.get(DAY, params={"date": day.isoformat()})
    assert r.status_code == 200, r.text
    return {b["booking_code"]: b for c in r.json()["courts"] for b in c["bookings_without_room"]}


async def play_now(code: str) -> None:
    """Buổi chơi vừa bắt đầu."""
    start = datetime.now(UTC)
    async with SessionLocal() as s:
        await s.execute(
            update(Booking)
            .where(Booking.code == code)
            .values(play_date=today(), start_at=start, end_at=start + timedelta(hours=1))
        )
        await s.commit()


async def book_paid(anon, admin, phone: str, day: date) -> str:
    """Thêm một đơn online đã trả tiền; worker chưa xử lý sự kiện."""
    court = await new_court(admin)
    body = (await checkout(anon, [(court["code"], 9)], day, phone)).json()
    assert await simulate(admin, body["pay_ref"], body["amount"]) == "applied"
    return f"{body['order_code']}-01"


async def drop_profile(phone: str) -> None:
    """Worker chưa kịp tạo hồ sơ tạm khi tiền về."""
    async with SessionLocal() as s:
        await s.execute(delete(Customer).where(Customer.phone == phone))
        await s.commit()


async def seats(room_id: int) -> int:
    async with SessionLocal() as s:
        return await s.scalar(select(func.count()).where(PlayRoomMember.room_id == room_id))


# ------------------------------------------------------------------ thấy lượt chưa có phòng


async def test_day_lists_online_bookings_without_a_room(anon, admin, staff, phones, sign_up):
    """Chỉ booking còn hiệu lực, chưa kết thúc, người đặt chưa là hội viên; không SĐT."""
    phone, day = phones(), today() + timedelta(days=1)
    kept, gone = await guest_books(anon, admin, phone, day, hours=(9, 11))
    await cancel(admin, gone)
    r = await admin.get(DAY, params={"date": day.isoformat()})
    [court] = [
        c
        for c in r.json()["courts"]
        if c["bookings_without_room"] and c["bookings_without_room"][0]["booking_code"] == kept
    ]
    [row] = court["bookings_without_room"]
    async with SessionLocal() as s:
        b = await s.scalar(select(Booking).where(Booking.code == kept))
    assert row["customer_name"] == "Khách Web"
    assert datetime.fromisoformat(row["start_at"]) == b.start_at
    assert datetime.fromisoformat(row["end_at"]) == b.end_at
    assert court["rooms"] == [] and phone not in r.text

    # Khách đặt ở quầy có phòng rồi: không nằm trong danh sách
    counter = (await adm.room_for(staff, admin, None, adm.temp("Khách Quầy", phones())))["code"]
    assert counter not in await waiting(admin, today())
    # Khách tự đăng ký: phòng tới theo job, không cần Admin mở nữa
    await sign_up(phone)
    assert kept not in await waiting(admin, day)


async def test_ended_booking_is_not_listed_or_opened(anon, admin, phones):
    phone = phones()
    [code] = await guest_books(anon, admin, phone, today() + timedelta(days=1))
    await play_now(code)
    assert code in await waiting(admin, today())
    await end_play(code)
    assert code not in await waiting(admin, today())
    r = await open_room(admin, code)
    assert r.status_code == 409 and code_of(r) == "E-ROOM-17"
    assert await rooms_of([code]) == [] and await user_of(phone) is None


async def test_day_does_not_query_per_booking(anon, admin, phones):
    """Màn tự tải lại mỗi 10 giây: thêm booking không thêm câu truy vấn."""
    day = today() + timedelta(days=200)
    await guest_books(anon, admin, phones(), day)
    counted = 0

    def count(*_args) -> None:
        nonlocal counted
        counted += 1

    async def cost() -> int:
        nonlocal counted
        counted = 0
        event.listen(engine.sync_engine, "before_cursor_execute", count)
        try:
            await waiting(admin, day)
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", count)
        return counted

    one = await cost()
    for _ in range(3):
        await guest_books(anon, admin, phones(), day, hours=(9, 11))
    assert len(await waiting(admin, day)) == 7
    assert await cost() == one


# ------------------------------------------------------------------ mở phòng


async def test_open_makes_the_booker_a_member_and_host(anon, admin, phones, published):
    phone, key = phones(), idem()
    [code] = await guest_books(anon, admin, phone, today() + timedelta(days=5))
    before = await customer_of(phone)
    async with SessionLocal() as s:  # hồ sơ tạm đã có tên khác tên ghi lúc đặt: giữ tên hồ sơ
        await s.execute(
            update(Customer).where(Customer.id == before.id).values(full_name="Tên Hồ Sơ")
        )
        await s.commit()
    mark = await last_audit_id()

    r = await open_room(admin, code, key)
    assert r.status_code == 200, r.text
    d = r.json()
    assert (d["room"]["booking_code"], d["writable"]) == (code, True)
    host = row_of(d, "Tên Hồ Sơ")
    assert (host["role"], host["can_be_host"]) == ("host", True) and phone not in r.text
    after = await customer_of(phone)
    assert (after.id, after.kind, after.source) == (before.id, "member", "counter")
    assert host["member_code"] == after.member_code
    assert (await user_of(phone)).must_change_password is True
    assert published == [{d["room"]["room_id"]}]
    logs = await logs_since(mark)
    assert [x.action for x in logs] == ["member.promote", "room.admin.opened"]
    assert {x.actor_type for x in logs} == {"admin"}
    assert phone not in json.dumps([x.detail for x in logs])

    # Gửi lại cùng key, rồi bấm lần nữa: vẫn phòng đó, không ghi thêm gì
    assert (await open_room(admin, code, key)).json() == d
    again = await open_room(admin, code)
    assert again.status_code == 200 and again.json() == d
    assert len(await rooms_of([code])) == 1 and await seats(d["room"]["room_id"]) == 1
    assert len(await logs_since(mark)) == 2
    assert code not in await waiting(admin, today() + timedelta(days=5))


async def test_open_without_any_profile_uses_the_booking_name(anon, admin, phones):
    phone = phones()
    [code] = await guest_books(anon, admin, phone, today() + timedelta(days=5))
    await drop_profile(phone)
    mark = await last_audit_id()
    r = await open_room(admin, code)
    assert r.status_code == 200, r.text
    c = await customer_of(phone)
    assert (c.kind, c.full_name) == ("member", "Khách Web")
    assert row_of(r.json(), "Khách Web")["member_code"] == c.member_code
    assert (await user_of(phone)).must_change_password is True
    logs = await logs_since(mark)
    assert [x.action for x in logs] == ["member.create", "room.admin.opened"]
    assert phone not in json.dumps([x.detail for x in logs])


async def test_open_when_the_guest_just_registered(anon, admin, phones, sign_up):
    """SĐT vừa thành hội viên, job chưa chạy: mở được, không đụng hồ sơ hay tài khoản của họ."""
    phone = phones()
    [code] = await guest_books(anon, admin, phone, today() + timedelta(days=5))
    client = await sign_up(phone)
    before = await customer_of(phone)
    r = await open_room(admin, code)
    assert r.status_code == 200, r.text
    after = await customer_of(phone)
    assert (after.id, after.version, after.source) == (before.id, before.version, "self_register")
    assert (await user_of(phone)).must_change_password is False
    r = await client.get(f"{online.MA}/rooms/by-booking/{code}")
    assert r.status_code == 200, r.text
    await tick()  # job sau đó không tạo thêm
    assert len(await rooms_of([code])) == 1


async def test_open_returns_the_room_the_job_already_made(anon, admin, phones, sign_up):
    phone = phones()
    [code] = await guest_books(anon, admin, phone, today() + timedelta(days=5))
    await sign_up(phone)
    await tick()
    [room] = await rooms_of([code])
    mark = await last_audit_id()
    r = await open_room(admin, code)
    assert r.status_code == 200 and r.json()["room"]["room_id"] == room.id
    assert r.json()["version"] == 1 and await logs_since(mark) == []
    await end_play(code)  # buổi đã qua: từ chối kể cả khi có phòng
    r = await open_room(admin, code)
    assert r.status_code == 409 and code_of(r) == "E-ROOM-17"


async def test_open_twice_and_job_at_the_same_time_make_one_room(anon, admin, phones):
    phone = phones()
    [code] = await guest_books(anon, admin, phone, today() + timedelta(days=5))
    results = await asyncio.gather(open_room(admin, code), tick(), open_room(admin, code), tick())
    assert [results[0].status_code, results[2].status_code] == [200, 200]
    [room] = await rooms_of([code])
    assert {results[i].json()["room"]["room_id"] for i in (0, 2)} == {room.id}
    assert await seats(room.id) == 1


async def test_other_blocks_of_the_same_guest_follow_by_themselves(anon, admin, phones):
    """Đơn nhiều khối, nhiều ngày: mở một khối, các khối khác có phòng ở lượt job kế tiếp."""
    phone = phones()
    far = await book_paid(anon, admin, phone, today() + timedelta(days=9))
    codes = await guest_books(anon, admin, phone, today() + timedelta(days=5), hours=(9, 11, 14))
    r = await open_room(admin, codes[1])
    assert r.status_code == 200, r.text
    await tick()
    rooms = await rooms_of([*codes, far])
    assert [x.booking_code for x in rooms] == [*codes, far]
    assert {x.host_customer_id for x in rooms} == {(await customer_of(phone)).id}


async def test_open_refusals(anon, admin, phones):
    phone = phones()
    code, gone = await guest_books(anon, admin, phone, today() + timedelta(days=5), hours=(9, 11))
    await cancel(admin, gone)
    r = await open_room(admin, gone)
    assert r.status_code == 409 and code_of(r) == "E-ROOM-17"
    assert await user_of(phone) is None  # bị từ chối thì không tạo gì
    r = await open_room(admin, "BK-20260101-999-01")
    assert r.status_code == 404 and code_of(r) == "E-NOT-FOUND"

    async with SessionLocal() as s:
        await s.execute(
            update(Customer)
            .where(Customer.phone == phone)
            .values(kind="member", member_code="HV9990", is_active=False)
        )
        await s.commit()
    r = await open_room(admin, code)
    assert r.status_code == 409 and code_of(r) == "E-MEM-10"
    assert "HV9990" in r.json()["detail"]["message"]
    assert await rooms_of([code]) == []


async def test_open_needs_both_permissions(anon, admin, staff, customer):
    assert (await open_room(anon, "BK-1")).status_code == 401
    assert (await open_room(customer, "BK-1")).status_code == 403
    assert (await open_room(staff, "BK-1")).status_code == 403  # có member.manage, thiếu manage
    both = {Perm.PLAY_ROOMS_MANAGE, Perm.PLAY_ROOMS_MONITOR}
    async with staff_perms({Perm.PLAY_ROOMS_MANAGE}):
        assert (await open_room(staff, "BK-1")).status_code == 403
    async with staff_perms(both):
        assert (await open_room(staff, "BK-1")).status_code == 404
    async with staff_perms(both, {Perm.MEMBER_MANAGE}):
        assert (await open_room(staff, "BK-1")).status_code == 403
    r = await admin.post(f"{OPEN}/BK-1/room")
    assert r.status_code == 400 and code_of(r) == "E-SEC-2"


# ------------------------------------------------------------------ Host chưa có tài khoản (KV-16)


async def test_walk_in_host_gets_an_account_and_the_room_shows(staff, admin, people, phones):
    phone = phones()
    room = await adm.counter_room(staff, admin, phone)
    friend = await people("Bạn Chơi")
    d = await done(admin, room.id, "/members", {"member_code": friend.code})
    assert d["host_needs_account"] is True
    outsider = await people("Người Ngoài")
    assert (await outsider.client.get(f"{ROOMS}/{room.id}")).status_code == 404
    before, mark = await customer_of(phone), await last_audit_id()

    r = await open_room(admin, room.booking_code)
    assert r.status_code == 200, r.text
    d, after = r.json(), await customer_of(phone)
    assert d["host_needs_account"] is False and row_of(d, "Khách Quầy")["can_be_host"] is True
    assert (after.id, after.kind, after.full_name) == (before.id, "member", "Khách Quầy")
    assert (await user_of(phone)).must_change_password is True
    assert (await outsider.client.get(f"{ROOMS}/{room.id}")).status_code == 200
    assert [x.action for x in await logs_since(mark)] == ["member.promote"]
    assert phone not in r.text

    again = await open_room(admin, room.booking_code)  # bấm lần nữa: không đổi gì thêm
    assert again.status_code == 200 and again.json() == d
    assert (await customer_of(phone)).version == after.version
    assert len(await logs_since(mark)) == 1
    assert await notified(phone) == ["room.host_assigned"]


async def test_second_online_booking_of_a_known_guest(anon, admin, phones):
    """Đặt online lần hai khi đã có hồ sơ tạm: job tạo phòng ngay, Host chưa có tài khoản."""
    phone = phones()
    await guest_books(anon, admin, phone, today() + timedelta(days=1))
    code = await book_paid(anon, admin, phone, today() + timedelta(days=1))
    await tick()
    [room] = await rooms_of([code])
    assert (await view(admin, room.id))["host_needs_account"] is True
    r = await open_room(admin, code)
    assert r.status_code == 200, r.text
    assert r.json()["room"]["room_id"] == room.id and r.json()["host_needs_account"] is False
    assert (await user_of(phone)).must_change_password is True


async def test_two_presses_at_once_make_one_account(staff, admin, phones):
    phone = phones()
    room = await adm.counter_room(staff, admin, phone)
    mark = await last_audit_id()
    results = await asyncio.gather(*(open_room(admin, room.booking_code) for _ in range(2)))
    assert [r.status_code for r in results] == [200, 200]
    assert [x.action for x in await logs_since(mark)] == ["member.promote"]
    assert await notified(phone) == ["room.host_assigned"]


async def test_inactive_host_is_not_switched_back_on(staff, admin, people):
    host = await people("Chủ Nghỉ")
    room = (await adm.room_for(staff, admin, host.code))["room"]
    await adm.set_customer(host.phone, is_active=False)
    assert (await view(admin, room.id))["host_needs_account"] is False  # không mời bấm nút
    r = await open_room(admin, room.booking_code)
    assert r.status_code == 200, r.text
    assert (await customer_of(host.phone)).is_active is False
    assert row_of(r.json(), "Chủ Nghỉ")["can_be_host"] is False


# ------------------------------------------------------------------ đi trọn


async def test_whole_session_of_an_online_guest(anon, admin, phones):
    """Đặt online chưa có hồ sơ -> Admin mở phòng -> thêm 3 khách -> đánh, lưu tỉ số -> người đặt
    đăng nhập bằng mật khẩu ban đầu, đổi mật khẩu, thấy buổi chơi."""
    phone = phones()
    [code] = await guest_books(anon, admin, phone, today() + timedelta(days=1))
    await play_now(code)
    assert (await waiting(admin, today()))[code]["customer_name"] == "Khách Web"
    room_id = (await open_room(admin, code)).json()["room"]["room_id"]
    for name in ("Khách Một", "Khách Hai", "Khách Ba"):
        d = await done(admin, room_id, "/guests", {"full_name": name, "phone": phones()})
    ids = [m["id"] for m in d["members"]]
    await done(admin, room_id, "/lineup", {"team_a": ids[:2], "team_b": ids[2:]}, "PUT")
    await done(admin, room_id, "/start")
    r = await act(admin, room_id, "/matches/1/result", {"score_a": 21, "score_b": 18})
    assert r.status_code == 200, r.text
    assert (await view(admin, room_id))["room"]["matches_finished"] == 1

    async with _client() as c:
        assert (await sign_in(c, phone, phone)).json()["account"]["must_change_password"] is True
        r = await c.post(f"{API}/auth/password/change", json={"new_password": "MatKhauMoi1"})
        assert r.status_code == 200, r.text
        [item] = (await c.get(f"{online.MA}/play-history")).json()["items"]
        assert (item["room_id"], item["wins"]) == (room_id, 1)
        texts = [i["text"] for i in (await c.get(f"{online.MA}/notifications")).json()["items"]]
        assert any(t.startswith("Sân đã mở phòng") for t in texts)
