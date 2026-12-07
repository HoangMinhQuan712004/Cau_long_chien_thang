"""Giới hạn request khi đông người (07/12): webhook báo tiền, khách chung một IP, đăng nhập."""

import asyncio
import threading
import time

from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.core.security import create_token
from app.main import app
from app.modules.auth import login
from tests.conftest import API

ME = f"{API}/auth/me"


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_payment_webhook_is_not_counted_with_ordinary_requests(monkeypatch):
    # Bị 429 là mất xác nhận thanh toán: cổng thanh toán gửi mọi giao dịch từ vài IP
    monkeypatch.setattr(settings, "RATE_LIMIT_IP_PER_MINUTE", 2)
    async with _client() as c:
        assert [(await c.get(ME)).status_code for _ in range(3)][-1] == 429
        hook = [
            (await c.post(f"{API}/payments/sepay/webhook", json={})).status_code for _ in range(10)
        ]
    assert 429 not in hook, hook


async def test_webhook_has_its_own_limit(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_WEBHOOK_PER_MINUTE", 3)
    async with _client() as c:
        hook = [
            (await c.post(f"{API}/payments/sepay/webhook", json={})).status_code for _ in range(4)
        ]
    assert hook[-1] == 429 and 429 not in hook[:3], hook


async def test_people_sharing_one_ip_have_their_own_allowance(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 3)
    a = {"Cookie": f"access_token={create_token('900000001', 'access')}"}
    b = {"Cookie": f"access_token={create_token('900000002', 'access')}"}
    async with _client() as c:
        first = [(await c.get(ME, headers=a)).status_code for _ in range(4)]
        assert first[-1] == 429 and 429 not in first[:3], first
        assert (await c.get(ME, headers=b)).status_code != 429, "another member, same IP"
        assert (await c.get(ME)).status_code != 429, "a guest, same IP"


async def test_a_forged_session_cookie_gets_no_allowance_of_its_own(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_IP_PER_MINUTE", 3)
    async with _client() as c:
        codes = [
            (await c.get(ME, headers={"Cookie": f"access_token=fake{i}"})).status_code
            for i in range(4)
        ]
    assert codes[-1] == 429, codes


async def test_signing_in_does_not_block_other_requests(monkeypatch):
    main = threading.get_ident()
    threads: list[int] = []

    def slow(password: str, hashed: str) -> bool:
        threads.append(threading.get_ident())
        time.sleep(0.5)
        return False

    monkeypatch.setattr(login, "verify_password", slow)
    async with _client() as c:
        body = {"login": "0900000000", "password": "Wrong-Pass1"}
        origin = {"Origin": settings.ALLOWED_ORIGINS[0]}
        signing_in = asyncio.create_task(c.post(f"{API}/auth/sign-in", json=body, headers=origin))
        async with asyncio.timeout(5):
            while not threads:
                await asyncio.sleep(0.01)
        started = time.perf_counter()
        await c.get(ME)
        took = time.perf_counter() - started
        assert (await signing_in).status_code == 401
    assert threads and main not in threads
    assert took < 0.4, f"another request waited {took:.2f}s for a password check"
