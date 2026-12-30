"""Máy đo ghi được cú đập của khách Host thêm, khách Admin thêm và người đặt ở quầy.

Người đặt ở quầy chỉ có hồ sơ tạm mà số đo chỉ ghi cho hội viên, nên bắt đầu trận thì hồ sơ tạm
trong đội hình thành hội viên **cùng id, không có tài khoản** (mật khẩu ban đầu của sân là SĐT).
"""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.core.db import SessionLocal
from app.modules.auth import api as auth
from app.modules.members import enrollment, manage, profiles
from app.modules.play_rooms.models import PlayRoom, PlayRoomMember
from tests import test_device_link as dl
from tests import test_play_rooms as base
from tests import test_play_rooms_admin as adm
from tests.conftest import API, idem, last_audit_id, new_registered, sign_in
from tests.test_play_rooms import code_of
from tests.test_play_rooms_admin import (
    act,
    counter_room,
    customer_of,
    done,
    logs_since,
    row_of,
    set_customer,
    user_of,
    view,
)
from tests.test_play_rooms_host_guest import add, names_on_board

people, phones, cleanup = adm.people, adm.phones, dl.cleanup
HOST, BY_HOST, BY_ADMIN, WALK_IN = "Chủ Phòng", "Khách Host Thêm", "Khách Admin Thêm", "Khách Quầy"


@pytest.fixture(autouse=True)
async def no_match_left_playing():
    """Trận còn chơi thì ``sync_courts`` của test khác cũng phát lệnh cho sân đó."""
    made: list[int] = []
    yield made
    async with SessionLocal() as s:
        await s.execute(update(PlayRoom).where(PlayRoom.id.in_(made)).values(status="closed"))
        await s.commit()


async def walk_in_room(staff, admin, phone: str, rooms: list[int]) -> PlayRoom:
    """Phòng của người đặt ở quầy: Host là hồ sơ tạm."""
    room = await counter_room(staff, admin, phone, WALK_IN)
    rooms.append(room.id)
    return room


async def line_up(admin, room_id: int, team_a: list[str], team_b: list[str]) -> dict:
    fmt = {1: "1v1", 2: "2v2"}[len(team_a)]
    d = await done(admin, room_id, "/format", {"format": fmt}, "PUT")
    teams = {
        "team_a": [row_of(d, name)["id"] for name in team_a],
        "team_b": [row_of(d, name)["id"] for name in team_b],
    }
    return await done(admin, room_id, "/lineup", teams, "PUT")


async def singles(staff, admin, phones, rooms: list[int], phone: str) -> PlayRoom:
    """Như trên, đã xếp trận đơn với một khách Admin thêm."""
    room = await walk_in_room(staff, admin, phone, rooms)
    await done(admin, room.id, "/guests", {"full_name": BY_ADMIN, "phone": phones()})
    await line_up(admin, room.id, [WALK_IN], [BY_ADMIN])
    return room


# ------------------------------------------------------------------ trọn đường


@pytest.mark.parametrize(
    ("who", "started_by"),
    [(BY_HOST, "host"), (BY_ADMIN, "admin"), (WALK_IN, "admin"), (WALK_IN, "host")],
)
async def test_smash_of_every_guest_is_kept(
    who, started_by, staff, admin, people, phones, no_match_left_playing
):
    """Bắt đầu -> máy đo nhận đúng id, đội, vị trí -> gửi cú đập với id đó -> có số đo, có tên trên
    Bảng xếp hạng -> khách vào tài khoản của mình: cùng hồ sơ, số đo còn nguyên."""
    phone = {name: phones() for name in (BY_HOST, BY_ADMIN, WALK_IN)}
    host = await people(HOST)
    room = await walk_in_room(staff, admin, phone[WALK_IN], no_match_left_playing)
    d = await done(admin, room.id, "/members", {"member_code": host.code})
    await done(admin, room.id, f"/members/{row_of(d, HOST)['id']}/transfer-host")
    r = await add(host.client, room.id, BY_HOST, phone[BY_HOST])
    assert r.status_code == 200, r.text
    await done(admin, room.id, "/guests", {"full_name": BY_ADMIN, "phone": phone[BY_ADMIN]})
    d = await line_up(admin, room.id, [BY_HOST, WALK_IN], [BY_ADMIN, HOST])
    ids = {name: (await customer_of(p)).id for name, p in phone.items()}

    if started_by == "host":
        r = await base.post(host.client, f"/{room.id}/start", {"version": d["version"]})
        assert r.status_code == 200, r.text
    else:
        await done(admin, room.id, "/start")

    broker = dl.Broker()
    await dl.run_sync(broker)
    [start] = broker.on(room.resource_code)
    assert (start["type"], start["mode"]) == ("match.start", "doubles")
    assert start["players"] == [
        {"id": str(ids[BY_HOST]), "side": "A", "slot": "left"},
        {"id": str(ids[WALK_IN]), "side": "A", "slot": "right"},
        {"id": str(ids[BY_ADMIN]), "side": "B", "slot": "left"},
        {"id": str(host.customer_id), "side": "B", "slot": "right"},
    ]

    ref, now = dl.shot_ref(), datetime.now(UTC)
    shot = dl.raw(
        shot_id=ref,
        match_id=start["match_id"],
        player_id=str(ids[who]),
        impact_utc=now.isoformat(),
        speed_kmh=496.0,
    )
    assert await dl.take(room.resource_code, shot) == "recorded"
    assert (await dl.saved(ref)).customer_id == ids[who]
    assert who in await names_on_board(host.client)

    assert await user_of(phone[who]) is None
    async with new_registered(phone[who], who):
        assert await user_of(phone[who]) is not None
    assert (await customer_of(phone[who])).id == ids[who]
    assert (await dl.saved(ref)).customer_id == ids[who]
    assert who in await names_on_board(host.client)


async def test_guest_typed_by_the_admin_registers_under_another_name(
    staff, admin, people, phones, no_match_left_playing
):
    """Cùng hồ sơ, mã HV, lịch sử, số đo. Hồ sơ giữ Họ tên quầy ghi (khác khách Host thêm – KV-19),
    kể cả khi khách gõ tên khác; khách tự sửa được ở Hồ sơ của tôi."""
    phone = phones()
    room = await walk_in_room(staff, admin, phones(), no_match_left_playing)
    await done(admin, room.id, "/guests", {"full_name": BY_ADMIN, "phone": phone})
    await line_up(admin, room.id, [BY_ADMIN], [WALK_IN])
    await done(admin, room.id, "/start")
    before = await customer_of(phone)
    ref = dl.shot_ref()
    now = datetime.now(UTC).isoformat()
    shot = dl.raw(shot_id=ref, player_id=str(before.id), impact_utc=now, speed_kmh=495.0)
    assert await dl.take(room.resource_code, shot) == "recorded"
    await done(admin, room.id, "/matches/1/result", {"score_a": 21, "score_b": 9})

    async with new_registered(phone, "Tên Khách Tự Gõ") as client:
        after = await customer_of(phone)
        assert (after.id, after.member_code) == (before.id, before.member_code)
        assert (after.full_name, after.source) == (BY_ADMIN, "counter")
        assert (await dl.saved(ref)).customer_id == before.id
        [item] = (await client.get(f"{base.MA}/play-history")).json()["items"]
        assert (item["room_id"], item["wins"]) == (room.id, 1)
        assert BY_ADMIN in await names_on_board(client)


async def test_guest_without_account_never_hides_the_room(staff, admin, people, phones):
    """Phòng ẩn hay hiện chỉ theo Host. Khách này không làm Host được tới khi có tài khoản."""
    host, viewer = await people(HOST), await people("Người Xem")
    room = (await base.room_for(staff, admin, host.code))["room"]
    phone = phones()
    d = await done(admin, room.id, "/guests", {"full_name": BY_ADMIN, "phone": phone})
    guest = row_of(d, BY_ADMIN)
    assert guest["can_be_host"] is False  # web chỉ hiện "Chuyển Host" khi true
    r = await act(admin, room.id, f"/members/{guest['id']}/transfer-host")
    assert r.status_code == 409 and code_of(r) == "E-ROOM-16"
    for client in (host.client, viewer.client):
        assert (await base.detail(client, room.id))["is_hidden"] is False
        rooms = (await client.get(base.ROOMS)).json()
        assert str(room.id) in json.dumps(rooms)

    async with new_registered(phone, BY_ADMIN):
        assert row_of(await view(admin, room.id), BY_ADMIN)["can_be_host"] is True


# ------------------------------------------------------------------ hồ sơ tạm thành hội viên


async def test_walk_in_becomes_a_member_without_an_account(
    staff, admin, phones, anon, no_match_left_playing
):
    phone = phones()
    room = await singles(staff, admin, phones, no_match_left_playing, phone)
    temp = await customer_of(phone)
    assert temp.kind == "temp"  # mới xếp đội thì chưa nâng
    mark = await last_audit_id()
    await done(admin, room.id, "/start")

    c = await customer_of(phone)
    assert (c.id, c.kind, c.source, c.full_name) == (temp.id, "member", "counter", WALK_IN)
    assert c.member_code and c.is_active
    assert await user_of(phone) is None
    assert (await sign_in(anon, phone, phone)).status_code == 401
    logs = await logs_since(mark)
    assert [x.action for x in logs] == ["member.promote", "room.admin.started"]
    assert logs[0].entity_code == c.member_code and logs[0].actor_type == "admin"
    assert phone not in json.dumps([x.detail for x in logs])

    # Tài khoản vẫn do nhân viên bấm "Tạo tài khoản cho Host"
    assert (await view(admin, room.id))["host_needs_account"] is True
    path = f"{API}/play-rooms/admin/bookings/{room.booking_code}/room"
    r = await admin.post(path, headers=idem())
    assert r.status_code == 200 and r.json()["host_needs_account"] is False, r.text
    assert (await user_of(phone)).must_change_password is True
    after = await customer_of(phone)
    assert (after.id, after.member_code) == (c.id, c.member_code)
    assert (await sign_in(anon, phone, phone)).status_code == 200


async def test_a_refused_start_changes_nobody(staff, admin, phones, no_match_left_playing):
    phone = phones()
    room = await walk_in_room(staff, admin, phone, no_match_left_playing)
    await done(admin, room.id, "/guests", {"full_name": BY_ADMIN, "phone": phones()})
    mark = await last_audit_id()

    async def refused(code: str, **body) -> None:
        r = await act(admin, room.id, "/start", body)
        assert (r.status_code, code_of(r)) == (409, code), r.text
        assert (await customer_of(phone)).kind == "temp"
        assert "member.promote" not in [x.action for x in await logs_since(mark)]

    await refused("E-ROOM-8")  # chưa xếp ai
    await line_up(admin, room.id, [WALK_IN], [BY_ADMIN])
    await refused("E-ROOM-6", version=99)
    later = datetime.now(UTC) + timedelta(hours=2)
    async with SessionLocal() as s:
        await s.execute(
            update(PlayRoom)
            .where(PlayRoom.id == room.id)
            .values(start_at=later, end_at=later + timedelta(hours=1))
        )
        await s.commit()
    await refused("E-ROOM-10")


async def test_only_people_in_the_lineup_are_upgraded(staff, admin, phones, no_match_left_playing):
    phone = phones()
    room = await walk_in_room(staff, admin, phone, no_match_left_playing)
    for name in ("Khách Một", "Khách Hai"):
        await done(admin, room.id, "/guests", {"full_name": name, "phone": phones()})
    await line_up(admin, room.id, ["Khách Một"], ["Khách Hai"])
    await done(admin, room.id, "/start")
    assert (await customer_of(phone)).kind == "temp"


async def test_a_stopped_member_stays_stopped(staff, admin, phones, no_match_left_playing):
    """Ngừng sau khi đã vào phòng: trận vẫn chạy như trước, không ai bật lại, cú đập không ghi."""
    phone, other = phones(), phones()
    room = await walk_in_room(staff, admin, phones(), no_match_left_playing)
    for name, number in (("Đang Ngừng", phone), (BY_ADMIN, other)):
        await done(admin, room.id, "/guests", {"full_name": name, "phone": number})
    await set_customer(phone, is_active=False)
    before = await customer_of(phone)
    await line_up(admin, room.id, ["Đang Ngừng"], [BY_ADMIN])
    await done(admin, room.id, "/start")
    c = await customer_of(phone)
    assert (c.is_active, c.version, c.member_code) == (False, before.version, before.member_code)
    shot = dl.raw(shot_id=dl.shot_ref(), player_id=str(c.id))
    assert await dl.take(room.resource_code, shot) == "unknown_member"


# ------------------------------------------------------------------ nâng không được


@pytest.mark.parametrize("failure", ["no_code_left", "database"])
async def test_the_match_starts_even_when_the_upgrade_fails(
    failure, staff, admin, phones, monkeypatch, caplog, no_match_left_playing
):
    """Hết mã HV (E-MEM-4) hay DB từ chối: trận vẫn bắt đầu, hồ sơ giữ nguyên là hồ sơ tạm; trận sau
    thử lại."""
    phone = phones()
    room = await singles(staff, admin, phones, no_match_left_playing, phone)
    mark = await last_audit_id()

    async def taken(_session) -> str:
        async with SessionLocal() as s:
            return await s.scalar(
                select(profiles.Customer.member_code).where(
                    profiles.Customer.member_code.is_not(None)
                )
            )

    with monkeypatch.context() as m:
        if failure == "no_code_left":
            m.setattr(profiles, "CODE_MAX", 0)
        else:  # UNIQUE(member_code)
            m.setattr(manage, "next_code", taken)
        d = await done(admin, room.id, "/start")
    assert d["room"]["current_match"]["status"] == "playing"
    c = await customer_of(phone)
    assert (c.kind, c.member_code, c.version) == ("temp", None, 1)
    assert [x.action for x in await logs_since(mark)] == ["room.admin.started"]
    [warning] = [r.getMessage() for r in caplog.records if "not upgraded" in r.getMessage()]
    assert phone not in caplog.text and WALK_IN not in caplog.text and str(room.id) in warning

    await done(admin, room.id, "/matches/1/result", {"score_a": 21, "score_b": 9})
    await line_up(admin, room.id, [WALK_IN], [BY_ADMIN])
    await done(admin, room.id, "/start")
    assert (await customer_of(phone)).kind == "member"


# ------------------------------------------------------------------ khóa, chạy cùng lúc


async def test_locks_are_taken_in_the_order_registration_uses(
    staff, admin, phones, monkeypatch, no_match_left_playing
):
    """Mọi SĐT (theo thứ tự) -> mã HV -> dòng hồ sơ. Khóa mã HV rồi mới khóa SĐT thứ hai thì chờ
    chéo với người đang đăng ký bằng số đó."""
    numbers = sorted([phones(), phones()], reverse=True)
    room = await walk_in_room(staff, admin, numbers[0], no_match_left_playing)
    await counter_room(staff, admin, numbers[1], "Khách Quầy Hai")
    async with SessionLocal() as s:
        s.add(PlayRoomMember(room_id=room.id, customer_id=(await customer_of(numbers[1])).id))
        await s.commit()
    await line_up(admin, room.id, [WALK_IN], ["Khách Quầy Hai"])
    order: list[str] = []

    def spy(module, name: str, label) -> None:
        real = getattr(module, name)

        async def wrapped(*args):
            order.append(label(*args))
            return await real(*args)

        monkeypatch.setattr(module, name, wrapped)

    spy(auth, "lock_phone", lambda _s, phone: phone)
    spy(enrollment, "lock_codes", lambda _s: "codes")
    spy(enrollment, "lock_by_phone", lambda _s, phone: f"row {phone}")
    await done(admin, room.id, "/start")
    low, high = sorted(numbers)
    assert order == [low, high, "codes", f"row {low}", f"row {high}"]
    codes = {(await customer_of(n)).member_code for n in numbers}
    assert len(codes) == 2 and None not in codes


async def test_two_rooms_of_one_walk_in_start_at_once(staff, admin, phones, no_match_left_playing):
    phone = phones()
    rooms = [await singles(staff, admin, phones, no_match_left_playing, phone) for _ in range(2)]
    mark = await last_audit_id()
    results = await asyncio.gather(*(act(admin, r.id, "/start") for r in rooms))
    assert [r.status_code for r in results] == [200, 200]
    assert (await customer_of(phone)).kind == "member"
    actions = [x.action for x in await logs_since(mark)]
    assert actions.count("member.promote") == 1 and actions.count("room.admin.started") == 2


async def test_walk_in_registers_while_the_match_starts(
    staff, admin, phones, no_match_left_playing
):
    """Ai tới trước cũng được: một hồ sơ, một mã HV, khách có tài khoản do chính mình đặt."""
    phone = phones()
    room = await singles(staff, admin, phones, no_match_left_playing, phone)
    temp = await customer_of(phone)

    async def sign_up() -> None:
        async with new_registered(phone, "Khách Tự Đăng Ký"):
            pass

    started, _ = await asyncio.gather(act(admin, room.id, "/start"), sign_up())
    assert started.status_code == 200, started.text
    c = await customer_of(phone)
    assert (c.id, c.kind, c.full_name, c.is_active) == (temp.id, "member", WALK_IN, True)
    assert (await user_of(phone)).must_change_password is False
