"""Mục 335: người quản trị thêm người chơi và điều khiển phòng thay Host (``play_rooms.manage``).

Cùng luật và mã lỗi với Host, thao tác được cả khi Host là hồ sơ tạm (khách đặt ở quầy). Khách mới
có tài khoản ngay như Thêm hội viên; hồ sơ và chỗ trong phòng cùng một transaction.
"""

import ast
import asyncio
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import delete, func, select, update

from app.core.audit import AuditLog
from app.core.db import SessionLocal
from app.core.permissions import DEFAULT_ROLE_PERMS, Perm
from app.modules.audit_log import catalog
from app.modules.auth.models import RolePermission, User
from app.modules.booking_engine.models import Booking
from app.modules.member_inbox.models import MemberNotification
from app.modules.members.models import Customer
from app.modules.play_rooms import live
from app.modules.play_rooms.common import rooms_entered
from app.modules.play_rooms.models import PlayRoom, PlayRoomMember, PlayRoomRequest
from tests import test_play_rooms as base
from tests.conftest import API, _client, idem, last_audit_id, sign_in, unique_phone
from tests.helpers_booking import temp
from tests.test_front_desk_booking import cancel_paid
from tests.test_play_rooms import MA, code_of, notifications, room_for

ADM = f"{API}/play-rooms/admin/rooms"
MEMBERS = f"{API}/members"
people = base.people  # hội viên có tài khoản liên kết, đã đăng nhập
MANAGE, MONITOR = Perm.PLAY_ROOMS_MANAGE, Perm.PLAY_ROOMS_MONITOR

# (phương thức, đường dẫn, nội dung ngoài ``version``) của mọi API ghi
WRITES = [
    ("POST", "/members", {"member_code": "HV9998"}),
    ("POST", "/guests", {"full_name": "Khách Lạ", "phone": "0811111111"}),
    ("POST", "/members/1/kick", {}),
    ("POST", "/members/1/transfer-host", {}),
    ("PUT", "/format", {"format": "1v1"}),
    ("POST", "/draw", {}),
    ("PUT", "/lineup", {"team_a": [1], "team_b": [2]}),
    ("POST", "/start", {}),
    ("POST", "/matches/1/result", {"score_a": 21, "score_b": 9}),
]
IDS = [f"{m} {p}" for m, p, _ in WRITES]


@pytest.fixture
async def phones():
    """SĐT do test tạo hồ sơ -> dọn hồ sơ + tài khoản sau test."""
    made: list[str] = []

    def new() -> str:
        made.append(unique_phone())
        return made[-1]

    yield new
    async with SessionLocal() as s:
        await s.execute(delete(Customer).where(Customer.phone.in_(made)))
        await s.execute(delete(User).where(User.phone.in_(made)))
        await s.commit()


@pytest.fixture
def published(monkeypatch) -> list[set[int]]:
    calls: list[set[int]] = []

    async def fake(room_ids: set[int]) -> None:
        calls.append(set(room_ids))

    monkeypatch.setattr(live, "publish", fake)
    return calls


@asynccontextmanager
async def staff_perms(add: set[Perm], drop: set[Perm] = frozenset()):
    """Đổi quyền Nhân viên trong lúc test rồi trả lại như cũ."""
    async with SessionLocal() as s:
        s.add_all(RolePermission(role="staff", perm=p.value) for p in add)
        await s.execute(
            delete(RolePermission).where(RolePermission.perm.in_([p.value for p in drop]))
        )
        await s.commit()
    try:
        yield
    finally:
        async with SessionLocal() as s:
            await s.execute(
                delete(RolePermission).where(RolePermission.perm.in_([p.value for p in add]))
            )
            s.add_all(RolePermission(role="staff", perm=p.value) for p in drop)
            await s.commit()


async def view(admin, room_id: int) -> dict:
    r = await admin.get(f"{ADM}/{room_id}")
    assert r.status_code == 200, r.text
    return r.json()


async def send(client, room_id: int, path: str, body: dict, method: str = "POST", headers=None):
    return await client.request(
        method, f"{ADM}/{room_id}{path}", json=body, headers=headers or idem()
    )


async def act(admin, room_id: int, path: str, body: dict | None = None, method: str = "POST"):
    """Gửi kèm ``version`` hiện tại của phòng."""
    version = (await view(admin, room_id))["version"]
    return await send(admin, room_id, path, {"version": version, **(body or {})}, method)


async def done(admin, room_id: int, path: str, body: dict | None = None, method="POST") -> dict:
    r = await act(admin, room_id, path, body, method)
    assert r.status_code == 200, r.text
    return r.json()


def row_of(detail: dict, name: str) -> dict:
    [m] = [m for m in detail["members"] if m["full_name"] == name]
    return m


async def counter_room(staff, admin, phone: str, name: str = "Khách Quầy") -> PlayRoom:
    """Phòng của khách đặt ở quầy: Host là hồ sơ tạm, không có tài khoản."""
    return (await room_for(staff, admin, None, temp(name, phone)))["room"]


async def fill(room_id: int, count: int) -> None:
    async with SessionLocal() as s:
        s.add_all(PlayRoomMember(room_id=room_id, customer_id=-n) for n in range(1, count + 1))
        await s.commit()


async def customer_of(phone: str) -> Customer | None:
    async with SessionLocal() as s:
        return await s.scalar(select(Customer).where(Customer.phone == phone))


async def user_of(phone: str) -> User | None:
    async with SessionLocal() as s:
        return await s.scalar(select(User).where(User.phone == phone))


async def set_customer(phone: str, **values) -> None:
    async with SessionLocal() as s:
        await s.execute(update(Customer).where(Customer.phone == phone).values(**values))
        await s.commit()


async def logs_since(mark: int) -> list[AuditLog]:
    async with SessionLocal() as s:
        return list(
            await s.scalars(select(AuditLog).where(AuditLog.id > mark).order_by(AuditLog.id))
        )


# ------------------------------------------------------------------ quyền


@pytest.mark.parametrize(("method", "path", "body"), WRITES, ids=IDS)
async def test_only_managers_can_write(method, path, body, admin, staff, customer, anon):
    """NV chỉ có quyền xem, hội viên, chưa đăng nhập: không ghi được. Có quyền -> qua cửa quyền."""
    sent = {"version": 1, **body}
    assert (await send(anon, 10**9, path, sent, method)).status_code == 401
    assert (await send(customer, 10**9, path, sent, method)).status_code == 403
    async with staff_perms({MONITOR}):
        r = await send(staff, 10**9, path, sent, method)
        assert r.status_code == 403 and code_of(r) == "E-AUTH-2"
    async with staff_perms({MANAGE}):  # kết quả trả chi tiết phòng nên phải xem được phòng
        r = await send(staff, 10**9, path, sent, method)
        assert r.status_code == 403 and code_of(r) == "E-AUTH-2"
    async with staff_perms({MANAGE, MONITOR}):
        r = await send(staff, 10**9, path, sent, method)
        assert r.status_code == 404 and code_of(r) == "E-NOT-FOUND"
    r = await send(admin, 10**9, path, sent, method)
    assert r.status_code == 404 and code_of(r) == "E-NOT-FOUND"


async def test_new_guest_also_needs_member_manage(admin, staff, phones):
    """Thêm khách mới tạo tài khoản nên cần ``member.manage``; hội viên có sẵn thì không."""
    async with staff_perms({MANAGE, MONITOR}, {Perm.MEMBER_MANAGE}):
        body = {"version": 1, "full_name": "Khách", "phone": phones()}
        assert (await send(staff, 10**9, "/guests", body)).status_code == 403
        body = {"version": 1, "member_code": "HV9998"}
        assert (await send(staff, 10**9, "/members", body)).status_code == 404


async def test_manage_is_off_for_staff_and_listed_in_roles_tab(admin):
    assert MANAGE not in DEFAULT_ROLE_PERMS["staff"]
    roles = (await admin.get(f"{API}/admin/roles")).json()
    [group] = [g for g in roles["groups"] if g["key"] == "monitor"]
    assert [p["key"] for p in group["perms"]] == [MONITOR.value, MANAGE.value]


@pytest.mark.parametrize(("method", "path", "body"), WRITES, ids=IDS)
async def test_writes_need_idempotency_key_and_our_origin(method, path, body, admin):
    sent = {"version": 1, **body}
    r = await admin.request(method, f"{ADM}/1{path}", json=sent)
    assert r.status_code == 400 and code_of(r) == "E-SEC-2"
    r = await send(admin, 1, path, sent, method, {**idem(), "Origin": "https://evil.example"})
    assert r.status_code == 403 and code_of(r) == "E-SEC-1"


# ------------------------------------------------------------------ trạng thái phòng


async def test_every_write_refuses_old_version_closed_and_cancelled_room(staff, admin, phones):
    """Host là hồ sơ tạm: vẫn tới được phòng, và bị từ chối đúng như Host."""
    room = await counter_room(staff, admin, phones())
    for method, path, body in WRITES:
        r = await send(admin, room.id, path, {"version": 99, **body}, method)
        assert r.status_code == 409 and code_of(r) == "E-ROOM-6", path

    cancelled = await room_for(staff, admin, None, temp("Khách Hủy", phones()))
    await cancel_paid(admin, {"code": cancelled["code"], "version": 1})
    past = datetime.now(UTC) - timedelta(hours=3)
    async with SessionLocal() as s:  # hết giờ + ân hạn, worker chưa kịp đóng
        await s.execute(
            update(PlayRoom)
            .where(PlayRoom.id == room.id)
            .values(start_at=past, end_at=past + timedelta(hours=1))
        )
        await s.commit()
    for room_id in (room.id, cancelled["room"].id):
        assert (await view(admin, room_id))["writable"] is False
        for method, path, body in WRITES:
            r = await act(admin, room_id, path, body, method)
            assert r.status_code == 409 and code_of(r) == "E-ROOM-1", path


async def test_detail_has_what_the_screen_needs(staff, admin, people, phones):
    phone = phones()
    room = await counter_room(staff, admin, phone)
    guest = await people("Trần Thị Khách")
    d = await done(admin, room.id, "/members", {"member_code": guest.code})
    assert d == await view(admin, room.id)  # trả đúng chi tiết mới nhất
    assert d["version"] == 2 and d["writable"] is True
    can_start = datetime.fromisoformat(d["can_start_from"])
    assert can_start == room.start_at - timedelta(minutes=15)
    host, added = row_of(d, "Khách Quầy"), row_of(d, "Trần Thị Khách")
    assert (host["role"], host["can_be_host"]) == ("host", False)  # hồ sơ tạm: chưa có tài khoản
    assert (added["role"], added["can_be_host"]) == ("member", True)
    async with SessionLocal() as s:
        ids = set(
            await s.scalars(select(PlayRoomMember.id).where(PlayRoomMember.room_id == room.id))
        )
    assert {host["id"], added["id"]} == ids
    assert phone not in json.dumps(d) and guest.phone not in json.dumps(d)


# ------------------------------------------------------------------ thêm hội viên có sẵn


async def test_add_member_joins_at_once_and_settles_requests(staff, admin, people, published):
    """Vào cuối Hàng chờ; yêu cầu đang chờ khép lại; báo tin nói là sân; phát live một lần."""
    host, guest = await people("Chủ Phòng"), await people("Người Xin")
    room = (await room_for(staff, admin, host.code))["room"]
    v = await base.version(guest.client, room.id)
    r = await base.post(guest.client, f"/{room.id}/join-requests", {"version": v})
    assert r.status_code == 200, r.text
    r = await base.post(
        host.client, f"/{room.id}/invites", {"version": v + 1, "phone": guest.phone}
    )
    assert r.status_code == 200, r.text
    published.clear()

    mark, key = await last_audit_id(), idem()
    body = {"member_code": guest.code.lower(), "version": v + 2}
    r = await send(admin, room.id, "/members", body, headers=key)
    assert r.status_code == 200, r.text
    assert r.json()["version"] == v + 3 and published == [{room.id}]
    again = await send(admin, room.id, "/members", body, headers=key)
    assert again.json() == r.json() and published == [{room.id}]  # gửi lại: không làm lần hai

    async with SessionLocal() as s:
        rows = list(
            await s.scalars(
                select(PlayRoomMember)
                .where(PlayRoomMember.room_id == room.id)
                .order_by(PlayRoomMember.waiting_since)
            )
        )
        pending = await s.scalar(
            select(func.count()).where(
                PlayRoomRequest.room_id == room.id, PlayRoomRequest.status == "pending"
            )
        )
    assert [m.customer_id for m in rows] == [host.customer_id, guest.customer_id]
    assert pending == 0

    texts = [i["text"] for i in (await notifications(guest.client))["items"]]
    [text] = [t for t in texts if "thêm bạn vào phòng" in t]
    assert text.startswith("Sân ") and "Host" not in text
    [log] = await logs_since(mark)
    assert (log.actor_type, log.action, log.entity_code) == (
        "admin",
        "room.admin.member_added",
        str(room.id),
    )
    assert guest.phone not in json.dumps(log.detail)
    d = await base.detail(host.client, room.id)  # Host thấy người mới, không còn yêu cầu chờ
    assert len(d["members"]) == 2 and d["join_requests"] == d["invites"] == []


async def test_add_member_refusals(staff, admin, people, phones):
    host, guest = await people("Chủ Phòng"), await people("Người Thêm")
    room = (await room_for(staff, admin, host.code))["room"]

    r = await act(admin, room.id, "/members", {"member_code": "HV9998"})
    assert r.status_code == 422 and code_of(r) == "E-014"
    r = await act(admin, room.id, "/members", {"member_code": host.code})
    assert r.status_code == 409 and code_of(r) == "E-ROOM-4"
    await set_customer(guest.phone, is_active=False)
    r = await act(admin, room.id, "/members", {"member_code": guest.code})
    assert r.status_code == 409 and code_of(r) == "E-MEM-10"
    assert guest.code in r.json()["detail"]["message"]
    await set_customer(guest.phone, is_active=True, tier="Yếu")

    async with SessionLocal() as s:  # khoảng hạng áp như Host
        await s.execute(update(PlayRoom).where(PlayRoom.id == room.id).values(min_tier="Khá"))
        await s.commit()
    r = await act(admin, room.id, "/members", {"member_code": guest.code})
    assert r.status_code == 409 and code_of(r) == "E-ROOM-13"
    await set_customer(guest.phone, tier="Khá")
    await fill(room.id, 7)
    r = await act(admin, room.id, "/members", {"member_code": guest.code})
    assert r.status_code == 409 and code_of(r) == "E-ROOM-2"


async def test_admin_adds_while_host_approves_never_exceeds_eight(staff, admin, people):
    """Còn một chỗ: Host duyệt và Admin thêm cùng lúc -> chỉ một người vào."""
    host, a, b = await people("Chủ"), await people("Xin Vào"), await people("Được Thêm")
    room = (await room_for(staff, admin, host.code))["room"]
    await fill(room.id, 6)
    v = await base.version(a.client, room.id)
    await base.post(a.client, f"/{room.id}/join-requests", {"version": v})
    [req] = (await base.detail(host.client, room.id))["join_requests"]
    results = await asyncio.gather(
        base.post(host.client, f"/{room.id}/join-requests/{req['id']}/approve", {"version": v + 1}),
        send(admin, room.id, "/members", {"member_code": b.code, "version": v + 1}),
    )
    assert sorted(r.status_code for r in results) == [200, 409]
    assert len((await view(admin, room.id))["members"]) == 8


async def test_added_member_still_sees_the_room_after_leaving(staff, admin, people):
    """KV-14: thêm thẳng cũng là "từng ở phòng", kể cả sau khi bị mời ra."""
    host, guest = await people("Chủ"), await people("Khách")
    room = (await room_for(staff, admin, host.code))["room"]
    d = await done(admin, room.id, "/members", {"member_code": guest.code})
    await done(admin, room.id, f"/members/{row_of(d, 'Khách')['id']}/kick")
    async with SessionLocal() as s:
        assert await rooms_entered(s, guest.customer_id, [room]) == {room.id}
        assert await rooms_entered(s, 10**8, [room]) == set()


# ------------------------------------------------------------------ thêm khách mới


async def test_new_guest_becomes_member_with_account(staff, admin, phones):
    room = await counter_room(staff, admin, phones())
    phone, mark, key = phones(), await last_audit_id(), idem()
    body = {
        "full_name": "  Lê  Văn Mới ",
        "phone": f"+84 {phone[1:]}",
        "gender": "male",
        "tier": "Khá",
        "version": 1,
    }
    r = await send(admin, room.id, "/guests", body, headers=key)
    assert r.status_code == 200, r.text
    added = row_of(r.json(), "Lê Văn Mới")
    assert added["can_be_host"] is True and phone not in r.text
    again = await send(admin, room.id, "/guests", body, headers=key)
    assert again.status_code == 200 and again.json() == r.json()

    c = await customer_of(phone)
    assert (c.kind, c.member_code, c.gender, c.tier, c.source) == (
        "member",
        added["member_code"],
        "male",
        "Khá",
        "counter",
    )
    assert (await user_of(phone)).must_change_password is True
    logs = await logs_since(mark)
    assert [x.action for x in logs] == ["member.create", "room.admin.member_added"]
    assert {x.actor_type for x in logs} == {"admin"}
    assert phone not in json.dumps([x.detail for x in logs])  # SĐT che
    assert f"{phone[:4]} xxx {phone[-3:]}" in json.dumps(logs[1].detail)


async def test_guest_phone_of_a_member_suggests_that_member(staff, admin, people, phones):
    room = await counter_room(staff, admin, phones())
    known = await people("Hội Viên Cũ")
    body = {"full_name": "Hội Viên Cũ", "phone": known.phone}
    r = await act(admin, room.id, "/guests", body)
    assert r.status_code == 409 and code_of(r) == "E-018"
    assert r.json()["detail"]["member_code"] == known.code
    assert r.json()["detail"]["full_name"] == "Hội Viên Cũ"
    await set_customer(known.phone, is_active=False)
    r = await act(admin, room.id, "/guests", body)
    assert r.status_code == 409 and code_of(r) == "E-MEM-10"
    assert len((await view(admin, room.id))["members"]) == 1


async def test_guest_with_temp_profile_is_upgraded_only_when_name_matches(staff, admin, phones):
    """Cùng dòng hồ sơ, giữ lịch sử đặt sân; màn Hội viên vẫn không nâng (T-020 AC1)."""
    room = await counter_room(staff, admin, phones())
    phone = phones()
    other = await counter_room(staff, admin, phone, "Đặng Thị Hoa")
    before = await customer_of(phone)

    r = await act(admin, room.id, "/guests", {"full_name": "Đặng Thị Hà", "phone": phone})
    assert r.status_code == 409 and code_of(r) == "E-MEM-1"
    r = await admin.post(
        MEMBERS, json={"full_name": "Đặng Thị Hoa", "phone": phone}, headers=idem()
    )
    assert r.status_code == 409 and code_of(r) == "E-MEM-1"
    assert (await customer_of(phone)).kind == "temp" and await user_of(phone) is None

    mark = await last_audit_id()
    body = {"full_name": " dang  THI hoa", "phone": phone, "gender": "female", "tier": "Yếu"}
    d = await done(admin, room.id, "/guests", body)
    after = await customer_of(phone)
    assert (after.id, after.kind, after.full_name) == (before.id, "member", "Đặng Thị Hoa")
    assert (after.gender, after.tier, after.source) == ("female", "Yếu", "counter")
    assert after.version == before.version + 1
    assert row_of(d, "Đặng Thị Hoa")["member_code"] == after.member_code
    assert (await user_of(phone)).must_change_password is True
    logs = await logs_since(mark)
    assert [x.action for x in logs] == ["member.promote", "room.admin.member_added"]
    assert phone not in json.dumps([x.detail for x in logs])
    # Phòng khách này đặt ở quầy giờ có Host đủ điều kiện
    assert row_of(await view(admin, other.id), "Đặng Thị Hoa")["can_be_host"] is True


async def test_refused_guest_leaves_no_profile_or_account(staff, admin, phones):
    """Phòng đầy / ngoài khoảng hạng / phòng đóng: không để lại hồ sơ, tài khoản, nhật ký."""
    room = await counter_room(staff, admin, phones())
    known = phones()
    await counter_room(staff, admin, known, "Khách Tạm")
    fresh, mark = phones(), await last_audit_id()

    async def refused(code: str) -> None:
        for name, phone in (("Khách Mới", fresh), ("Khách Tạm", known)):
            r = await act(admin, room.id, "/guests", {"full_name": name, "phone": phone})
            assert r.status_code == 409 and code_of(r) == code, r.text
            assert await user_of(phone) is None
        assert await customer_of(fresh) is None
        assert (await customer_of(known)).kind == "temp"

    async with SessionLocal() as s:
        await s.execute(update(PlayRoom).where(PlayRoom.id == room.id).values(min_tier="Khá"))
        await s.commit()
    await refused("E-ROOM-13")
    async with SessionLocal() as s:
        await s.execute(update(PlayRoom).where(PlayRoom.id == room.id).values(min_tier=None))
        await s.commit()
    await fill(room.id, 7)
    await refused("E-ROOM-2")
    async with SessionLocal() as s:
        await s.execute(update(PlayRoom).where(PlayRoom.id == room.id).values(status="closed"))
        await s.commit()
    await refused("E-ROOM-1")
    assert await logs_since(mark) == []


async def test_the_walk_in_host_is_already_in_the_room(staff, admin, phones):
    """Nhập lại đúng khách đang là Host (hồ sơ tạm): báo đã ở trong phòng, hồ sơ không đổi."""
    phone = phones()
    room = await counter_room(staff, admin, phone)
    r = await act(admin, room.id, "/guests", {"full_name": "khach quay", "phone": phone})
    assert r.status_code == 409 and code_of(r) == "E-ROOM-4"
    assert (await customer_of(phone)).kind == "temp" and await user_of(phone) is None


async def test_nobody_joins_after_a_booking_cancelled_past_its_end(staff, admin, people, phones):
    """Hủy sau giờ kết thúc (T-052): còn ghi được tới hết ân hạn nhưng không nhận thêm người."""
    room, guest = await counter_room(staff, admin, phones()), await people("Người Thêm")
    ended = datetime.now(UTC) - timedelta(minutes=2)
    span = {"start_at": ended - timedelta(hours=1), "end_at": ended}
    async with SessionLocal() as s:
        await s.execute(update(PlayRoom).where(PlayRoom.id == room.id).values(**span))
        await s.execute(
            update(Booking)
            .where(Booking.code == room.booking_code)
            .values(
                **span, payment_status="cancelled", cancel_reason="Trừ tiền", cancelled_at=ended
            )
        )
        await s.commit()
    phone = phones()
    assert (await view(admin, room.id))["writable"] is True
    for path, body in (
        ("/members", {"member_code": guest.code}),
        ("/guests", {"full_name": "Khách Muộn", "phone": phone}),
    ):
        r = await act(admin, room.id, path, body)
        assert r.status_code == 409 and code_of(r) == "E-ROOM-1", path
    assert await customer_of(phone) is None
    await done(admin, room.id, "/format", {"format": "1v1"}, "PUT")  # người trong phòng vẫn chơi


async def test_no_account_prompt_once_play_has_ended(staff, admin, phones):
    """Trong ân hạn phòng còn ghi được nhưng lệnh tạo tài khoản đã từ chối: không mời bấm nút."""
    room = await counter_room(staff, admin, phones())
    assert (await view(admin, room.id))["host_needs_account"] is True
    ended = datetime.now(UTC) - timedelta(minutes=2)
    async with SessionLocal() as s:
        await s.execute(
            update(PlayRoom)
            .where(PlayRoom.id == room.id)
            .values(start_at=ended - timedelta(hours=1), end_at=ended)
        )
        await s.commit()
    d = await view(admin, room.id)
    assert (d["writable"], d["host_needs_account"]) == (True, False)


async def test_guest_input_errors_use_member_codes(staff, admin, phones):
    room = await counter_room(staff, admin, phones())
    r = await act(admin, room.id, "/guests", {"full_name": "  ", "phone": phones()})
    assert r.status_code == 422 and code_of(r) == "E-001"
    r = await act(admin, room.id, "/guests", {"full_name": "Khách", "phone": "12345"})
    assert r.status_code == 422 and code_of(r) == "E-002"


async def test_two_admins_add_the_same_phone(staff, admin, phones):
    """Hai phòng, cùng SĐT, cùng lúc: một hồ sơ; người sau được chỉ tới hội viên vừa tạo."""
    one, two = [await counter_room(staff, admin, phones()) for _ in range(2)]
    phone = phones()
    body = {"full_name": "Khách Chung", "phone": phone, "version": 1}
    results = await asyncio.gather(
        send(admin, one.id, "/guests", body), send(admin, two.id, "/guests", body)
    )
    assert sorted(r.status_code for r in results) == [200, 409]
    [lost] = [r for r in results if r.status_code == 409]
    assert code_of(lost) == "E-018"
    assert lost.json()["detail"]["member_code"] == (await customer_of(phone)).member_code


# ------------------------------------------------------------------ mời ra, chuyển Host


async def test_kick_and_transfer_follow_the_host_rules(staff, admin, people, phones):
    room = await counter_room(staff, admin, phones())
    a, b = await people("An Nhiên"), await people("Bình Minh")
    await done(admin, room.id, "/members", {"member_code": a.code})
    await set_customer(b.phone, nickname="Bi")
    d = await done(admin, room.id, "/members", {"member_code": b.code})
    host, ra, rb = (row_of(d, n)["id"] for n in ("Khách Quầy", "An Nhiên", "Bình Minh"))
    outsider = await people("Người Ngoài")
    hidden = f"{base.ROOMS}/{room.id}"
    assert (await outsider.client.get(hidden)).status_code == 404  # phòng còn ẩn

    r = await act(admin, room.id, f"/members/{host}/kick")
    assert r.status_code == 409 and code_of(r) == "E-ROOM-15"  # chuyển Host trước đã
    r = await act(admin, room.id, "/members/999999999/kick")
    assert r.status_code == 404
    async with SessionLocal() as s:  # khóa tài khoản: chưa làm Host được
        await s.execute(update(User).where(User.phone == b.phone).values(is_active=False))
        await s.commit()
    r = await act(admin, room.id, f"/members/{rb}/transfer-host")
    assert r.status_code == 409 and code_of(r) == "E-ROOM-16"

    mark = await last_audit_id()
    d = await done(admin, room.id, f"/members/{ra}/transfer-host")
    assert row_of(d, "An Nhiên")["role"] == "host"
    assert (await base.detail(a.client, room.id))["my_role"] == "host"  # phòng hiện ra
    assert (await outsider.client.get(hidden)).status_code == 200
    d = await done(admin, room.id, f"/members/{host}/kick")  # Host cũ giờ mời ra được
    assert [m["full_name"] for m in d["members"]] == ["An Nhiên", "Bình Minh"]
    logs = await logs_since(mark)
    assert [x.action for x in logs] == ["room.admin.host_transferred", "room.admin.kicked"]
    assert {x.actor_type for x in logs} == {"admin"}
    [text] = [
        i["text"]
        for i in (await notifications(a.client))["items"]
        if i["kind"] == "room.host_assigned"
    ]
    assert text.startswith("Sân ")
    async with SessionLocal() as s:  # khách chưa có tài khoản: không tạo thông báo
        assert not await s.scalar(
            select(func.count()).where(MemberNotification.customer_id == room.host_customer_id)
        )


async def test_kicked_member_is_told_by_the_venue(staff, admin, people):
    host, guest = await people("Chủ"), await people("Khách")
    room = (await room_for(staff, admin, host.code))["room"]
    d = await done(admin, room.id, "/members", {"member_code": guest.code})
    await done(admin, room.id, f"/members/{row_of(d, 'Khách')['id']}/kick")
    [text] = [
        i["text"]
        for i in (await notifications(guest.client))["items"]
        if i["kind"] == "room.kicked"
    ]
    assert text.startswith("Sân ") and "Host" not in text


async def told(client) -> list[str]:
    return [i["kind"] for i in (await notifications(client))["items"]]


async def test_people_added_to_a_hidden_room_get_no_dead_link(staff, admin, people, phones):
    """KV-17: Host là khách ở quầy thì hội viên chưa mở được phòng, chưa gửi thông báo có link."""
    room = await counter_room(staff, admin, phones())
    a, b = await people("An Nhiên"), await people("Bình Minh")
    await done(admin, room.id, "/members", {"member_code": a.code})
    d = await done(admin, room.id, "/members", {"member_code": b.code})
    await done(admin, room.id, f"/members/{row_of(d, 'Bình Minh')['id']}/kick")
    assert await told(a.client) == [] and await told(b.client) == []

    await done(admin, room.id, f"/members/{row_of(d, 'An Nhiên')['id']}/transfer-host")
    assert await told(a.client) == ["room.host_assigned"]
    await done(admin, room.id, "/members", {"member_code": b.code})  # phòng hiện rồi: báo lại
    assert await told(b.client) == ["room.added"]
    assert (await b.client.get(f"{base.ROOMS}/{room.id}")).status_code == 200


async def test_people_who_were_in_a_hidden_room_can_read_it(staff, admin, people, phones):
    """Lịch sử chơi của khách vào phòng khách quầy không dẫn vào 404; người ngoài và phòng của
    booking đã hủy vẫn 404."""
    room = await counter_room(staff, admin, phones())
    a, b, outsider = await people("An"), await people("Bình"), await people("Người Ngoài")
    for x in (a, b):
        d = await done(admin, room.id, "/members", {"member_code": x.code})
    await done(admin, room.id, f"/members/{row_of(d, 'Bình')['id']}/kick")

    async def statuses(client) -> set[int]:
        paths = ("", "/matches", "/ranking")
        return {(await client.get(f"{base.ROOMS}/{room.id}{p}")).status_code for p in paths}

    assert await statuses(a.client) == await statuses(b.client) == {200}
    seen = (await a.client.get(f"{base.ROOMS}/{room.id}")).json()
    assert (seen["is_hidden"], seen["status"]) == (True, "open")  # web ẩn nút ghi
    assert await statuses(outsider.client) == {404}
    assert not (await a.client.get(base.ROOMS)).json()["mine_count"]  # danh sách vẫn ẩn như cũ
    await cancel_paid(admin, {"code": room.booking_code, "version": 1})
    assert await statuses(a.client) == {404}


# ------------------------------------------------------------------ Host trong app (KV-6)


async def walk_in_room_run_by(member, staff, admin, phones) -> tuple[PlayRoom, dict]:
    """Phòng khách quầy, Admin thêm hội viên rồi chuyển Host cho người đó."""
    room = await counter_room(staff, admin, phones())
    d = await done(admin, room.id, "/members", {"member_code": member.code})
    [mid] = [m["id"] for m in d["members"] if m["member_code"] == member.code]
    return room, await done(admin, room.id, f"/members/{mid}/transfer-host")


async def test_host_cannot_hand_the_room_to_someone_without_account(staff, admin, people, phones):
    a = await people("An Nhiên")
    room, d = await walk_in_room_run_by(a, staff, admin, phones)
    r = await base.post(
        a.client,
        f"/{room.id}/members/{row_of(d, 'Khách Quầy')['id']}/transfer-host",
        {"version": d["version"]},
    )
    assert r.status_code == 409 and code_of(r) == "E-ROOM-16"
    assert "tài khoản" not in r.json()["detail"]["message"]  # không nói chuyện của người khác
    assert (await base.detail(a.client, room.id))["my_role"] == "host"


async def test_host_leaving_a_walk_in_keeps_the_room_for_the_admin(staff, admin, people, phones):
    """Chỉ còn khách chưa có tài khoản: không đóng phòng, Admin vẫn điều khiển được."""
    a = await people("An Nhiên")
    room, d = await walk_in_room_run_by(a, staff, admin, phones)
    r = await base.post(a.client, f"/{room.id}/leave", {"version": d["version"]})
    assert r.status_code == 200, r.text
    d = await view(admin, room.id)
    assert d["writable"] is True and d["host_needs_account"] is True
    assert [m["full_name"] for m in d["members"]] == ["Khách Quầy"]
    await done(admin, room.id, "/format", {"format": "1v1"}, "PUT")


# ------------------------------------------------------------------ đi trọn một buổi


async def test_whole_session_of_a_walk_in_booking(staff, admin, phones):
    """Đặt quầy cho khách tạm -> thêm 3 khách -> xếp đội -> bắt đầu -> lưu tỉ số -> khách mới đăng
    nhập bằng mật khẩu ban đầu, bị bắt đổi, thấy lịch sử chơi."""
    room = await counter_room(staff, admin, phones())
    names = ["Khách Một", "Khách Hai", "Khách Ba"]
    numbers = [phones() for _ in names]
    for name, phone in zip(names, numbers, strict=True):
        d = await done(admin, room.id, "/guests", {"full_name": name, "phone": phone})
    mark = await last_audit_id()

    d = await done(admin, room.id, "/format", {"format": "1v1"}, "PUT")
    assert d["room"]["format"] == "1v1"
    d = await done(admin, room.id, "/draw")
    assert d["room"]["current_match"]["status"] == "drawn"
    d = await done(admin, room.id, "/format", {"format": "2v2"}, "PUT")
    assert d["room"]["current_match"] is None
    r = await act(admin, room.id, "/start")
    assert r.status_code == 409 and code_of(r) == "E-ROOM-8"

    ids = {m["full_name"]: m["id"] for m in d["members"]}
    r = await act(admin, room.id, "/lineup", {"team_a": [1], "team_b": [2]}, "PUT")
    assert r.status_code == 422 and code_of(r) == "E-ROOM-12"
    lineup = {
        "team_a": [ids["Khách Một"], ids["Khách Hai"]],
        "team_b": [ids["Khách Ba"], ids["Khách Quầy"]],
    }
    d = await done(admin, room.id, "/lineup", lineup, "PUT")
    assert [p["full_name"] for p in d["room"]["current_match"]["team_a"]] == names[:2]
    d = await done(admin, room.id, "/start")
    assert d["room"]["current_match"]["status"] == "playing"
    r = await act(admin, room.id, f"/members/{ids['Khách Một']}/kick")
    assert r.status_code == 409 and code_of(r) == "E-ROOM-5"
    r = await act(admin, room.id, "/draw")
    assert r.status_code == 409 and code_of(r) == "E-ROOM-11"
    r = await act(admin, room.id, "/matches/1/result", {"score_a": 21, "score_b": 21})
    assert r.status_code == 422 and code_of(r) == "E-ROOM-9"
    d = await done(admin, room.id, "/matches/1/result", {"score_a": 21, "score_b": 15})
    assert d["room"]["last_match"]["winner"] == "a" and d["room"]["matches_finished"] == 1
    assert {m["queue_state"] for m in d["members"]} == {"waiting"}

    logs = await logs_since(mark)
    assert [x.action for x in logs] == [
        "room.admin.format_set",
        "room.admin.drawn",
        "room.admin.format_set",
        "room.admin.lineup_set",
        "member.promote",  # Khách Quầy đang là hồ sơ tạm: vào trận thì thành hội viên
        "room.admin.started",
        "room.admin.match_saved",
    ]
    assert {x.actor_type for x in logs} == {"admin"}
    r = await admin.get(f"{API}/admin/audit-log", params={"action": "room.admin.match_saved"})
    assert r.status_code == 200, r.text
    assert room.booking_code in r.text  # hiện trong Lịch sử thao tác

    async with _client() as c:
        r = await sign_in(c, numbers[0], numbers[0])
        assert r.status_code == 200 and r.json()["account"]["must_change_password"] is True
        r = await c.get(f"{MA}/play-history")
        assert r.status_code == 403 and code_of(r) == "E-AUTH-25"
        r = await c.post(f"{API}/auth/password/change", json={"new_password": "MatKhauMoi1"})
        assert r.status_code == 200, r.text
        r = await c.get(f"{MA}/play-history")
        assert r.status_code == 200, r.text
        [item] = r.json()["items"]
        assert (item["room_id"], item["matches"], item["wins"]) == (room.id, 1, 1)


async def test_start_waits_for_the_hour_like_the_host(staff, admin, people):
    host, guest = await people("Chủ"), await people("Khách")
    room = (await room_for(staff, admin, host.code))["room"]
    await done(admin, room.id, "/members", {"member_code": guest.code})
    await done(admin, room.id, "/format", {"format": "1v1"}, "PUT")
    await done(admin, room.id, "/draw")
    later = datetime.now(UTC) + timedelta(hours=2)
    async with SessionLocal() as s:
        await s.execute(
            update(PlayRoom)
            .where(PlayRoom.id == room.id)
            .values(start_at=later, end_at=later + timedelta(hours=1))
        )
        await s.commit()
    r = await act(admin, room.id, "/start")
    assert r.status_code == 409 and code_of(r) == "E-ROOM-10"


# ------------------------------------------------------------------ nhật ký


def test_every_admin_room_action_is_in_the_audit_screen():
    """Mọi mã ghi qua ``audit_room`` có bản ``room.admin.…`` ở danh mục Lịch sử thao tác."""
    root = Path(__file__).resolve().parents[1] / "app" / "modules" / "play_rooms"
    found = set()
    for path in root.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "audit_room":
                assert isinstance(node.args[2], ast.Constant), path.name
                found.add(node.args[2].value.replace("room.", "room.admin.", 1))
    assert len(found) == 9
    assert found <= set(catalog.BY_ACTION)
