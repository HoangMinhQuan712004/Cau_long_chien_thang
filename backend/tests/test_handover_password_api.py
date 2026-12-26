"""Thay mật khẩu được giao ở lần đăng nhập đầu – luồng API thật (cần DB)."""

from contextlib import asynccontextmanager

import pytest

from app.core.db import SessionLocal
from app.core.errors import AppError
from app.core.security import verify_password
from app.modules.auth import admin_account, sessions
from app.modules.auth.models import User
from tests.conftest import API, _client, finish_handover, sign_in

STAFF = f"{API}/admin/staff"
FIRST = f"{API}/admin/account/first-password"
GIVEN, CHOSEN, RESET = "Password123", "CuaRiengToi9", "DatLaiChoNV7"


def code(r) -> str:
    return r.json()["detail"]["code"]


async def test_staff_must_replace_the_given_password_before_working(admin):
    created = await admin.post(STAFF, json={"full_name": "Bàn Giao", "password": GIVEN})
    assert created.status_code == 201, created.text
    nv = created.json()

    async with _client() as c, _client() as elsewhere:
        signed = await sign_in(c, nv["username"], GIVEN)
        assert signed.json()["account"]["must_change_password"] is True
        await sign_in(elsewhere, nv["username"], GIVEN)

        blocked = await c.get(f"{API}/booking/calendar", params={"date": "2030-01-01"})
        assert (blocked.status_code, code(blocked)) == (403, "E-AUTH-25")
        me = await c.get(f"{API}/admin/auth/me")
        assert me.status_code == 200 and me.json()["account"]["must_change_password"] is True

        same = await c.post(FIRST, json={"new_password": GIVEN})
        assert (same.status_code, code(same)) == (422, "E-AUTH-40")
        assert (await c.post(FIRST, json={"new_password": CHOSEN})).status_code == 204

        allowed = await c.get(f"{API}/booking/calendar", params={"date": "2030-01-01"})
        assert allowed.status_code == 200, allowed.text
        me = await c.get(f"{API}/admin/auth/me")
        assert me.json()["account"]["must_change_password"] is False
        gone = await elsewhere.get(f"{API}/admin/auth/me")
        assert (gone.status_code, gone.json()["detail"]["reason"]) == (401, "password_changed")
        twice = await c.post(FIRST, json={"new_password": RESET})
        assert (twice.status_code, code(twice)) == (403, "E-AUTH-2")

    async with _client() as c:
        assert (await sign_in(c, nv["username"], GIVEN)).status_code == 401
        signed = await sign_in(c, nv["username"], CHOSEN)
        assert signed.json()["account"]["must_change_password"] is False

    # Admin đặt lại -> lại là mật khẩu được giao
    r = await admin.post(f"{STAFF}/{nv['id']}/password", json={"password": RESET})
    assert r.status_code == 204, r.text
    async with _client() as c:
        signed = await sign_in(c, nv["username"], RESET)
        assert signed.json()["account"]["must_change_password"] is True
        assert (await c.post(f"{API}/admin/auth/logout")).status_code == 204


# ---------------------------------------------------------- hai phiên DB: Admin đặt lại xen giữa


async def new_staff(admin, name: str) -> dict:
    created = await admin.post(STAFF, json={"full_name": name, "password": GIVEN})
    assert created.status_code == 201, created.text
    return created.json()


@asynccontextmanager
async def request_already_past_the_gate(client):
    """Session DB của một request đã kiểm phiên xong (``User`` đã nạp) nhưng chưa khóa dòng."""
    async with SessionLocal() as session:
        admin_session, user = await sessions.resolve(session, client.cookies["admin_session"])
        yield session, admin_session.id, user


async def assert_the_admin_password_won(staff_id: int) -> None:
    async with SessionLocal() as s:
        user = await s.get(User, staff_id)
    assert verify_password(RESET, user.hashed_password)
    assert user.must_change_password is True


async def refused(call, code_: str) -> AppError:
    with pytest.raises(AppError) as caught:
        await call
    assert caught.value.code == code_
    return caught.value


async def test_a_reset_by_the_admin_beats_a_first_password_already_on_its_way(admin):
    nv = await new_staff(admin, "Đang Đổi Dở")
    async with _client() as c:
        await sign_in(c, nv["username"], GIVEN)
        async with request_already_past_the_gate(c) as (session, session_id, user):
            r = await admin.post(f"{STAFF}/{nv['id']}/password", json={"password": RESET})
            assert r.status_code == 204, r.text

            error = await refused(
                admin_account.set_first_password(session, user, session_id, CHOSEN), "E-AUTH-1"
            )

    assert error.detail["reason"] == "password_changed"
    await assert_the_admin_password_won(nv["id"])


async def test_a_reset_by_the_admin_beats_a_profile_change_already_on_its_way(admin):
    nv = await new_staff(admin, "Đổi Ở Hồ Sơ")
    await finish_handover(User.id == nv["id"])
    async with _client() as c:
        await sign_in(c, nv["username"], GIVEN)
        async with request_already_past_the_gate(c) as (session, session_id, user):
            r = await admin.post(f"{STAFF}/{nv['id']}/password", json={"password": RESET})
            assert r.status_code == 204, r.text

            await refused(
                admin_account.change_password(session, user.id, session_id, GIVEN, CHOSEN),
                "E-AUTH-1",
            )

    await assert_the_admin_password_won(nv["id"])


async def test_the_second_of_two_first_passwords_is_refused(admin):
    nv = await new_staff(admin, "Bấm Hai Lần")
    async with _client() as c:
        await sign_in(c, nv["username"], GIVEN)
        async with request_already_past_the_gate(c) as (session, session_id, user):
            assert (await c.post(FIRST, json={"new_password": CHOSEN})).status_code == 204

            await refused(
                admin_account.set_first_password(session, user, session_id, RESET), "E-AUTH-2"
            )
