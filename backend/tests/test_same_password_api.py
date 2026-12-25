"""Mật khẩu mới trùng mật khẩu cũ (E-AUTH-40) qua API thật: phiên, token đặt lại, nhật ký."""

from sqlalchemy import select

from app.core.audit import AuditLog
from app.core.db import SessionLocal
from tests.conftest import (
    API,
    CUSTOMER_PASSWORD,
    _client,
    extra_admin,
    last_audit_id,
    new_customer,
    sign_in,
    unique_phone,
)
from tests.test_password_reset import NEW_PASSWORD, RESET, reset_token_for

CHANGE = f"{API}/auth/password/change"
ADMIN_CHANGE = f"{API}/admin/account/password"
ADMIN_PASSWORD = "Admin@12345"


def error_of(r) -> tuple[int, str]:
    return r.status_code, r.json()["detail"]["code"]


async def actions_since(since: int) -> list[str]:
    async with SessionLocal() as s:
        return list(await s.scalars(select(AuditLog.action).where(AuditLog.id > since)))


async def test_customer_change_keeps_every_session_until_the_password_differs():
    phone = unique_phone()
    async with new_customer(phone) as c, _client() as other:
        assert (await sign_in(other, phone, CUSTOMER_PASSWORD)).status_code == 200
        since = await last_audit_id()
        body = {"current_password": CUSTOMER_PASSWORD, "new_password": CUSTOMER_PASSWORD}
        assert error_of(await c.post(CHANGE, json=body)) == (422, "E-AUTH-40")
        assert await actions_since(since) == []
        for client in (c, other):
            assert (await client.get(f"{API}/auth/me")).status_code == 200

        r = await c.post(CHANGE, json={**body, "new_password": NEW_PASSWORD})
        assert r.status_code == 200, r.text
        assert (await other.get(f"{API}/auth/me")).status_code == 401


async def test_admin_change_keeps_every_session_until_the_password_differs():
    async with extra_admin(ADMIN_PASSWORD) as (_, phone), _client() as a, _client() as other:
        for client in (a, other):
            assert (await sign_in(client, phone, ADMIN_PASSWORD)).status_code == 200
        since = await last_audit_id()
        body = {"current_password": ADMIN_PASSWORD, "new_password": ADMIN_PASSWORD}
        assert error_of(await a.post(ADMIN_CHANGE, json=body)) == (422, "E-AUTH-40")
        assert await actions_since(since) == []
        assert (await other.get(f"{API}/admin/auth/me")).status_code == 200

        r = await a.post(ADMIN_CHANGE, json={**body, "new_password": NEW_PASSWORD})
        assert r.status_code == 204, r.text
        assert (await other.get(f"{API}/admin/auth/me")).status_code == 401
        assert (await a.get(f"{API}/admin/auth/me")).status_code == 200


async def test_reset_token_survives_a_reused_password(anon):
    phone = unique_phone()
    async with new_customer(phone) as c:
        body = {"reset_token": await reset_token_for(anon, phone), "password": CUSTOMER_PASSWORD}
        since = await last_audit_id()
        assert error_of(await anon.post(f"{RESET}/confirm", json=body)) == (422, "E-AUTH-40")
        assert await actions_since(since) == []
        assert (await c.get(f"{API}/auth/me")).status_code == 200

        r = await anon.post(f"{RESET}/confirm", json={**body, "password": NEW_PASSWORD})
        assert r.status_code == 204, r.text
        assert (await sign_in(anon, phone, NEW_PASSWORD)).status_code == 200
