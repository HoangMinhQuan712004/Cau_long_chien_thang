"""Mục 335, T1: Host tự thêm khách vãng lai vào phòng.

Khách thành hội viên (nguồn "Host thêm") nhưng **không** có tài khoản: mật khẩu ban đầu của sân là
SĐT nên Host mà tạo được tài khoản thì đăng nhập được vào số của người khác. Mọi lý do từ chối theo
SĐT là một câu, không lộ hồ sơ.
"""

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, func, select, update

from app.core.audit import AuditActor
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.security import hash_password
from app.modules.auth.models import Role, User
from app.modules.members import api as members
from app.modules.members import enrollment
from app.modules.members.models import Customer
from app.modules.play_rooms.models import PlayRoom, PlayRoomMember, PlayRoomRequest
from app.modules.records.models import SpeedRecord
from app.scripts.backfill_member_accounts import backfill
from tests import test_play_rooms_admin as adm
from tests import test_play_rooms_open as opened
from tests.conftest import API, idem, last_audit_id, new_registered, sign_in
from tests.helpers_booking import today
from tests.test_front_desk_booking import cancel_paid
from tests.test_play_rooms import MA, ROOMS, code_of, detail, room_for
from tests.test_play_rooms_admin import counter_room, customer_of, fill, logs_since, user_of, view
from tests.test_rooms_new_member import notified

people, phones, published = adm.people, adm.phones, adm.published
ASK_DESK, USE_INVITE = "E-MEM-12", "E-MEM-11"


async def add(client, room_id: int, name: str, phone: str, headers=None, **extra):
    body = {"full_name": name, "phone": phone, **extra}
    if "version" not in body:
        async with SessionLocal() as s:
            body["version"] = await s.scalar(select(PlayRoom.version).where(PlayRoom.id == room_id))
    return await client.post(f"{ROOMS}/{room_id}/guests", json=body, headers=headers or idem())


async def host_room(people, staff, admin, name: str = "Chủ Phòng"):
    host = await people(name)
    return host, (await room_for(staff, admin, host.code))["room"]


async def member_without_account(admin, name: str, phone: str, **values) -> Customer:
    """Hội viên sân thêm từ trước khi có tài khoản web."""
    r = await admin.post(f"{API}/members", json={"full_name": name, "phone": phone}, headers=idem())
    assert r.status_code == 201, r.text
    async with SessionLocal() as s:
        await s.execute(delete(User).where(User.phone == phone))
        if values:
            await s.execute(update(Customer).where(Customer.phone == phone).values(**values))
        await s.commit()
    return await customer_of(phone)


async def unverified_account(phone: str, **values) -> None:
    """Tài khoản web tự tạo đời cũ, chưa xác minh SĐT."""
    async with SessionLocal() as s:
        s.add(
            User(
                phone=phone,
                full_name="Tự Tạo",
                hashed_password=hash_password("Password123"),
                role=Role.MEMBER,
                is_active=True,
                **values,
            )
        )
        await s.commit()


# ------------------------------------------------------------------ thêm được


async def test_new_guest_joins_without_an_account(staff, admin, people, phones, published):
    host, room = await host_room(people, staff, admin)
    phone, mark, key = phones(), await last_audit_id(), idem()
    r = await add(
        host.client, room.id, " Lê  Vãng Lai ", phone, key, gender="male", tier="Khá", version=1
    )
    assert r.status_code == 200, r.text
    d = r.json()
    assert [(m["display_name"], m["is_guest"]) for m in d["members"]] == [
        ("Chủ Phòng", False),
        ("Lê Vãng Lai", True),
    ]
    assert d["version"] == 2 and phone not in r.text and published == [{room.id}]
    again = await add(
        host.client, room.id, " Lê  Vãng Lai ", phone, key, gender="male", tier="Khá", version=1
    )
    assert again.json() == d and published == [{room.id}]

    c = await customer_of(phone)
    assert (c.kind, c.source, c.gender, c.tier) == ("member", "room_host", "male", "Khá")
    assert c.member_code and await user_of(phone) is None
    async with SessionLocal() as s:
        accepted = await s.scalar(
            select(func.count()).where(
                PlayRoomRequest.room_id == room.id,
                PlayRoomRequest.customer_id == c.id,
                PlayRoomRequest.status == "accepted",
            )
        )
    assert accepted == 1

    logs = await logs_since(mark)
    assert [x.action for x in logs] == ["member.create", "room.guest_added"]
    assert {(x.actor_type, x.actor_label) for x in logs} == {
        ("customer", f"Hội viên · {host.code}")
    }
    text = json.dumps([x.detail for x in logs])
    assert phone not in text and f"{phone[:4]} xxx {phone[-3:]}" in text and c.member_code in text
    r = await admin.get(f"{API}/admin/audit-log", params={"action": "room.guest_added"})
    assert r.status_code == 200 and c.member_code in r.text
    # Màn Hội viên của Admin thấy nguồn
    r = await admin.get(f"{API}/members/{c.member_code}")
    assert r.json()["source"] == "room_host"


async def test_matching_profiles_are_reused_not_overwritten(staff, admin, people, phones):
    """Hồ sơ tạm, hội viên chưa có tài khoản: tên khớp thì dùng đúng hồ sơ đó."""
    host, room = await host_room(people, staff, admin)
    temp_phone, member_phone = phones(), phones()
    await counter_room(staff, admin, temp_phone, "Đỗ Khách Quen")
    temp = await customer_of(temp_phone)
    old = await member_without_account(admin, "Trần Hội Viên", member_phone, tier="Khá")

    r = await add(host.client, room.id, "do khach  QUEN", temp_phone, gender="female", tier="Yếu")
    assert r.status_code == 200, r.text
    c = await customer_of(temp_phone)
    assert (c.id, c.kind, c.full_name, c.source) == (
        temp.id,
        "member",
        "Đỗ Khách Quen",
        "room_host",
    )
    assert (c.gender, c.tier) == ("female", "Yếu")  # hồ sơ tạm chưa có gì để ghi đè

    r = await add(host.client, room.id, "tran hoi vien", member_phone, gender="male", tier="Yếu")
    assert r.status_code == 200, r.text
    c = await customer_of(member_phone)
    assert (c.id, c.version, c.tier, c.gender, c.source) == (
        old.id,
        old.version,
        "Khá",
        old.gender,
        "counter",
    )
    assert await user_of(temp_phone) is None and await user_of(member_phone) is None
    r = await add(host.client, room.id, "Trần Hội Viên", member_phone)
    assert r.status_code == 409 and code_of(r) == "E-ROOM-4"


async def test_two_hosts_add_the_same_guest_at_once(staff, admin, people, phones):
    a, one = await host_room(people, staff, admin, "Chủ Một")
    b, two = await host_room(people, staff, admin, "Chủ Hai")
    phone = phones()
    results = await asyncio.gather(
        add(a.client, one.id, "Khách Chung", phone, version=1),
        add(b.client, two.id, "Khách Chung", phone, version=1),
    )
    assert [r.status_code for r in results] == [200, 200]
    cid = (await customer_of(phone)).id
    async with SessionLocal() as s:
        rooms = set(
            await s.scalars(select(PlayRoomMember.room_id).where(PlayRoomMember.customer_id == cid))
        )
    assert rooms == {one.id, two.id}


# ------------------------------------------------------------------ từ chối theo SĐT


async def test_member_with_account_must_be_invited(staff, admin, people, phones):
    host, room = await host_room(people, staff, admin)
    known = await people("Có Tài Khoản")
    for name in ("Có Tài Khoản", "Tên Khác"):
        r = await add(host.client, room.id, name, known.phone)
        assert r.status_code == 409 and code_of(r) == USE_INVITE
        assert set(r.json()["detail"]) == {"code", "message"} and known.code not in r.text
    assert "Mời hội viên" in r.json()["detail"]["message"]


async def test_every_other_refusal_looks_the_same(staff, admin, people, phones, monkeypatch):
    """Tên không khớp, Ngừng, số của Admin / NV, tài khoản khóa / chưa xác minh, hồ sơ có trình độ
    ngoài khoảng, quầy vừa tạo cùng lúc: cùng mã, cùng câu, không trường kèm."""
    host, room = await host_room(people, staff, admin)
    temp, member, stopped, locked, unverified, race = (phones() for _ in range(6))
    await counter_room(staff, admin, temp, "Nguyễn Bí Mật")
    await member_without_account(admin, "Nguyễn Bí Mật", member)
    await member_without_account(admin, "Nguyễn Bí Mật", stopped, is_active=False)
    await member_without_account(admin, "Nguyễn Bí Mật", locked)
    await unverified_account(locked, phone_verified_at=datetime.now(UTC))
    async with SessionLocal() as s:
        await s.execute(update(User).where(User.phone == locked).values(is_active=False))
        await s.commit()
    await unverified_account(unverified)
    await member_without_account(admin, "Nguyễn Bí Mật", race)
    mark = await last_audit_id()

    seen = [
        await add(host.client, room.id, "Người Lạ", temp),
        await add(host.client, room.id, "Người Lạ", member),
        await add(host.client, room.id, "Nguyễn Bí Mật", stopped),
        await add(host.client, room.id, "Nguyễn Bí Mật", locked),
        await add(host.client, room.id, "Tự Tạo", unverified),
        await add(host.client, room.id, "Ai Đó", settings.FIRST_ADMIN_PHONE),
    ]

    async def not_there_yet(*_args) -> None:
        return None

    with monkeypatch.context() as m:  # quầy lưu xong đúng sau lúc mình tra SĐT
        m.setattr(enrollment, "lock_by_phone", not_there_yet)
        seen.append(await add(host.client, room.id, "Nguyễn Bí Mật", race))

    async with SessionLocal() as s:  # khớp tên nhưng trình độ trong hồ sơ ngoài khoảng của phòng
        await s.execute(update(PlayRoom).where(PlayRoom.id == room.id).values(min_tier="Khá"))
        await s.commit()
    seen.append(await add(host.client, room.id, "Nguyễn Bí Mật", member, tier="Khá"))

    assert {r.status_code for r in seen} == {409}
    assert {r.text for r in seen} == {seen[0].text}
    assert code_of(seen[0]) == ASK_DESK and set(seen[0].json()["detail"]) == {"code", "message"}
    assert await logs_since(mark) == []
    assert len((await detail(host.client, room.id))["members"]) == 1


# ------------------------------------------------------------------ từ chối theo phòng


async def test_only_the_host_can_add(staff, admin, people, phones, anon, customer):
    host, room = await host_room(people, staff, admin)
    other = await people("Người Khác")
    phone = phones()
    r = await add(other.client, room.id, "Khách", phone)
    assert r.status_code == 403 and code_of(r) == "E-ROOM-7"
    assert (await add(anon, room.id, "Khách", phone)).status_code == 401
    assert (await add(customer, room.id, "Khách", phone)).status_code == 403
    assert (await add(admin, room.id, "Khách", phone)).status_code == 401  # phiên quản trị
    body = {"full_name": "Khách", "phone": phone, "version": 1}
    r = await host.client.post(f"{ROOMS}/{room.id}/guests", json=body)
    assert r.status_code == 400 and code_of(r) == "E-SEC-2"
    assert await customer_of(phone) is None


async def test_refused_by_the_room_leaves_nothing(staff, admin, people, phones):
    host, room = await host_room(people, staff, admin)
    fresh, known = phones(), phones()
    await counter_room(staff, admin, known, "Khách Tạm")
    mark = await last_audit_id()

    async def refused(code: str, room_id: int = room.id, **extra) -> None:
        for name, phone in (("Khách Mới", fresh), ("Khách Tạm", known)):
            r = await add(host.client, room_id, name, phone, **extra)
            assert (r.status_code, code_of(r)) == (409, code), r.text
        assert await customer_of(fresh) is None
        assert (await customer_of(known)).kind == "temp"

    await refused("E-ROOM-6", version=99)
    await fill(room.id, 7)
    await refused("E-ROOM-2")
    async with SessionLocal() as s:
        await s.execute(update(PlayRoom).where(PlayRoom.id == room.id).values(status="closed"))
        await s.commit()
    await refused("E-ROOM-1")
    assert await logs_since(mark) == []

    gone = await room_for(staff, admin, host.code)
    await cancel_paid(admin, {"code": gone["code"], "version": 1})
    r = await add(host.client, gone["room"].id, "Khách Mới", fresh)
    assert r.status_code == 404  # như mọi thao tác của Host trên phòng đã hủy


async def test_tier_is_required_when_the_room_has_a_range(staff, admin, people, phones):
    """KV-7: báo trước khi tra SĐT, câu nói với Host."""
    host, room = await host_room(people, staff, admin)
    async with SessionLocal() as s:
        await s.execute(update(PlayRoom).where(PlayRoom.id == room.id).values(min_tier="Khá"))
        await s.commit()
    phone = phones()
    for extra in ({}, {"tier": "Yếu"}):
        r = await add(host.client, room.id, "Khách", phone, **extra)
        assert r.status_code == 409 and code_of(r) == "E-ROOM-13"
        assert "Chọn trình độ" in r.json()["detail"]["message"]
    assert await customer_of(phone) is None
    r = await add(host.client, room.id, "Khách", phone, tier="Bán chuyên")
    assert r.status_code == 200, r.text


async def test_fifteen_tries_a_day_counting_failures(staff, admin, people, phones):
    """KV-5: tính theo Host, không theo phòng; gửi lại cùng mã thao tác không tính thêm."""
    host, room = await host_room(people, staff, admin)
    second = (await room_for(staff, admin, host.code))["room"]
    phone, key = phones(), idem()
    for _ in range(3):
        r = await add(host.client, room.id, "Khách Một", phone, key, version=1)
        assert r.status_code == 200, r.text
    for i in range(14):
        r = await add(host.client, room.id, "Khách", f"12{i}")  # sai định dạng cũng tính
        assert r.status_code == 422 and code_of(r) == "E-002"
    r = await add(host.client, second.id, "Khách Hai", phones())
    assert r.status_code == 429 and code_of(r) == "E-ROOM-18" and int(r.headers["retry-after"]) > 0
    other, his_room = await host_room(people, staff, admin, "Chủ Khác")
    assert (await add(other.client, his_room.id, "Khách Ba", phones())).status_code == 200


# ------------------------------------------------------------------ ai thấy nhãn Khách


async def test_only_the_host_sees_who_is_a_guest(staff, admin, people, phones):
    host, room = await host_room(people, staff, admin)
    friend = await people("Bạn Có Tài Khoản")
    await adm.done(admin, room.id, "/members", {"member_code": friend.code})
    r = await add(host.client, room.id, "Khách Vãng Lai", phones())
    d = r.json()
    assert {m["display_name"]: m["is_guest"] for m in d["members"]} == {
        "Chủ Phòng": False,
        "Bạn Có Tài Khoản": False,
        "Khách Vãng Lai": True,
    }
    seen = await detail(friend.client, room.id)
    assert not any(m["is_guest"] for m in seen["members"])
    guest = next(m["id"] for m in d["members"] if m["is_guest"])
    r = await host.client.post(
        f"{ROOMS}/{room.id}/members/{guest}/transfer-host",
        json={"version": d["version"]},
        headers=idem(),
    )
    assert r.status_code == 409 and code_of(r) == "E-ROOM-16"


# ------------------------------------------------------------------ xếp hạng, đăng ký sau


@pytest.fixture
async def measure():
    """``await measure(id, km/h)``: máy đo vừa ghi một cú đập. Dọn khi xong."""
    tag = f"test:{uuid.uuid4().hex[:8]}:"

    async def make(customer_id: int, kmh: int) -> None:
        async with SessionLocal() as s:
            s.add(
                SpeedRecord(
                    customer_id=customer_id,
                    speed_kmh=kmh,
                    measured_at=datetime.now(UTC),
                    source_ref=f"{tag}{uuid.uuid4()}",
                )
            )
            await s.commit()

    yield make
    async with SessionLocal() as s:
        await s.execute(delete(SpeedRecord).where(SpeedRecord.source_ref.like(f"{tag}%")))
        await s.commit()


async def names_on_board(client) -> list[str]:
    r = await client.get(
        f"{MA}/speed-ranking", params={"period": "month", "date": today().isoformat()}
    )
    assert r.status_code == 200, r.text
    return [x["display_name"] for x in r.json()["top"]]


async def test_guest_plays_ranks_then_registers(staff, admin, people, phones, measure):
    """Khách đăng ký sau: đúng hồ sơ, tên do khách tự nhập (KV-19), thấy lịch sử, vẫn trên bảng."""
    host, room = await host_room(people, staff, admin)
    phone = phones()
    d = (await add(host.client, room.id, "Khach Go Sai", phone)).json()
    ids = {m["display_name"]: m["id"] for m in d["members"]}
    for method, path, body in (
        ("PUT", "/format", {"format": "1v1"}),
        ("PUT", "/lineup", {"team_a": [ids["Khach Go Sai"]], "team_b": [ids["Chủ Phòng"]]}),
        ("POST", "/start", {}),
        ("POST", "/matches/1/result", {"score_a": 21, "score_b": 10}),
    ):
        r = await host.client.request(
            method,
            f"{ROOMS}/{room.id}{path}",
            json={"version": d["version"], **body},
            headers=idem(),
        )
        assert r.status_code == 200, r.text
        d = r.json()
    before = await customer_of(phone)
    await measure(before.id, 488)
    assert "Khach Go Sai" in await names_on_board(host.client)

    async with new_registered(phone, "Khách Tên Thật") as client:
        after = await customer_of(phone)
        assert (after.id, after.member_code) == (before.id, before.member_code)
        assert (after.full_name, after.source) == ("Khách Tên Thật", "self_register")
        [item] = (await client.get(f"{MA}/play-history")).json()["items"]
        assert (item["room_id"], item["wins"]) == (room.id, 1)
        assert "Khách Tên Thật" in await names_on_board(host.client)
        d = await detail(host.client, room.id)
        assert not any(m["is_guest"] for m in d["members"])
    # Chỉ lần đầu: xác minh lại số sau này không đổi tên nữa
    async with SessionLocal() as s:
        actor = AuditActor(type="customer", id=None, label="x")
        await members.ensure_member_for_phone(s, phone, "Tên Khác Nữa", actor)
        await s.commit()
    assert (await customer_of(phone)).full_name == "Khách Tên Thật"


async def test_member_added_at_the_counter_keeps_the_counter_name(admin, phones):
    phone = phones()
    await member_without_account(admin, "Tên Quầy Ghi", phone)
    async with new_registered(phone, "Tên Khách Gõ"):
        c = await customer_of(phone)
        assert (c.full_name, c.source) == ("Tên Quầy Ghi", "counter")


async def test_ranking_keeps_the_old_rules_for_accounts(staff, admin, people, phones, measure):
    """KV-4 chỉ thêm người **chưa có tài khoản nào**: khóa, chưa xác minh, Ngừng vẫn không lên."""
    viewer = await people("Người Xem")
    plain, locked, stopped = phones(), phones(), phones()
    a = await member_without_account(admin, "Chưa Có Tài Khoản", plain)
    b = await member_without_account(admin, "Tài Khoản Chưa Xác Minh", locked)
    await unverified_account(locked)
    c = await member_without_account(admin, "Đang Ngừng", stopped, is_active=False)
    for cid, kmh in ((a.id, 497), (b.id, 498), (c.id, 499)):
        await measure(cid, kmh)
    board = await names_on_board(viewer.client)
    assert "Chưa Có Tài Khoản" in board
    assert "Tài Khoản Chưa Xác Minh" not in board and "Đang Ngừng" not in board
    async with SessionLocal() as s:  # tắt hiện tên: ẩn danh như cũ
        await s.execute(update(Customer).where(Customer.id == a.id).values(show_on_records=False))
        await s.commit()
    assert "Chưa Có Tài Khoản" not in await names_on_board(viewer.client)


# ------------------------------------------------------------------ Admin cấp tài khoản (KV-20)


async def test_admin_gives_an_account_to_a_host_added_by_someone_else(staff, admin, people, phones):
    host, room = await host_room(people, staff, admin)
    phone = phones()
    await add(host.client, room.id, "Khách Quen", phone)
    guest = await customer_of(phone)
    his_room = (await room_for(staff, admin, guest.member_code))["room"]
    assert his_room.host_customer_id == guest.id
    assert (await view(admin, his_room.id))["host_needs_account"] is True

    mark = await last_audit_id()
    path = f"{API}/play-rooms/admin/bookings/{his_room.booking_code}/room"
    r = await admin.post(path, headers=idem())
    assert r.status_code == 200, r.text
    assert r.json()["host_needs_account"] is False
    assert adm.row_of(r.json(), "Khách Quen")["can_be_host"] is True
    assert (await user_of(phone)).must_change_password is True
    [log] = await logs_since(mark)
    assert log.action == "member.update" and phone not in json.dumps(log.detail)
    again = await admin.post(path, headers=idem())
    assert again.json() == r.json() and len(await logs_since(mark)) == 1


async def test_counter_cannot_give_an_account_to_a_number_a_host_typed(
    staff, admin, people, phones, anon, published
):
    """Host gõ số người khác rồi rời phòng: người đó thành Host nhưng không đặt sân này. Quầy có gọi
    thẳng API cũng không ra tài khoản (mật khẩu ban đầu = SĐT nên Host vào được ngay)."""
    host, room = await host_room(people, staff, admin)
    phone = phones()
    assert (await add(host.client, room.id, "Nạn Nhân", phone)).status_code == 200
    d = await detail(host.client, room.id)
    r = await host.client.post(
        f"{ROOMS}/{room.id}/leave", json={"version": d["version"]}, headers=idem()
    )
    assert r.status_code == 200, r.text
    victim = await customer_of(phone)
    before = await view(admin, room.id)
    assert before["room"]["host"]["customer_id"] == victim.id
    assert (before["host_without_account"], before["host_needs_account"]) == (True, False)

    mark, told = await last_audit_id(), await notified(phone)
    path = f"{API}/play-rooms/admin/bookings/{room.booking_code}/room"
    r = await admin.post(path, headers=idem())
    assert r.status_code == 200 and r.json() == before
    assert await user_of(phone) is None
    assert await logs_since(mark) == [] and await notified(phone) == told
    assert (await sign_in(anon, phone, phone)).status_code == 401


async def test_account_script_skips_guests_a_host_added(staff, admin, people, phones, anon):
    """Script tạo tài khoản hàng loạt: hội viên quầy chưa có tài khoản thì tạo, khách Host thêm thì
    không, vì số đó do Host gõ."""
    host, room = await host_room(people, staff, admin)
    typed, at_counter = phones(), phones()
    assert (await add(host.client, room.id, "Nạn Nhân", typed)).status_code == 200
    await member_without_account(admin, "Hội Viên Quầy", at_counter)
    await backfill()
    assert await user_of(typed) is None
    assert (await sign_in(anon, typed, typed)).status_code == 401
    assert (await user_of(at_counter)).must_change_password is True


async def test_added_guest_who_books_online_can_get_an_account(
    staff, admin, people, phones, anon, published
):
    """Khách do Host thêm rồi tự đặt online: đơn ghi theo SĐT vẫn nhận ra là người đặt sân."""
    host, room = await host_room(people, staff, admin)
    phone = phones()
    await add(host.client, room.id, "Khách Quen", phone)
    code = await opened.book_paid(anon, admin, phone, today() + timedelta(days=1))
    await opened.tick()
    [his_room] = await opened.rooms_of([code])
    assert (await view(admin, his_room.id))["host_needs_account"] is True
    r = await opened.open_room(admin, code)
    assert r.status_code == 200 and r.json()["host_needs_account"] is False, r.text
    assert (await user_of(phone)).must_change_password is True


async def test_added_guest_ends_up_last_in_the_queue(staff, admin, people, phones):
    host, room = await host_room(people, staff, admin)
    for name in ("Khách Một", "Khách Hai"):
        r = await add(host.client, room.id, name, phones())
    waits = [datetime.fromisoformat(m["waiting_since"]) for m in r.json()["members"]]
    assert waits == sorted(waits) and waits[-1] - waits[0] < timedelta(minutes=5)
