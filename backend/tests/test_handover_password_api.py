"""Thay mật khẩu được giao ở lần đăng nhập đầu – luồng API thật (cần DB)."""

from tests.conftest import API, _client, sign_in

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
