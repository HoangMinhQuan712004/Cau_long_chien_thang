"""Xác minh email trong Hồ sơ của tôi: ``/auth/email/request`` + ``/verify`` (cần DB)."""

import re
import uuid

import pytest
from sqlalchemy import select, update

from app.core.audit import AuditLog
from app.core.config import settings
from app.core.db import SessionLocal
from app.modules.auth.models import OtpCode, OtpPurpose, User
from app.modules.members.models import Customer
from tests.conftest import (
    API,
    CUSTOMER_PASSWORD,
    ENQUEUED_JOBS,
    age_otp_codes,
    last_audit_id,
    new_customer,
)
from tests.test_member_area import ME, body_of, linked_member

EMAIL_API = f"{API}/auth/email"


def new_email() -> str:
    return f"Lan.{uuid.uuid4().hex[:10]}@gmail.com"


async def set_email(client, email: str | None) -> dict:
    me = (await client.get(ME)).json()
    r = await client.put(ME, json=body_of(me, email=email))
    assert r.status_code == 200, r.text
    return r.json()


async def request_code(client, password: str = CUSTOMER_PASSWORD, email: str | None = None):
    """``email`` không truyền = địa chỉ đang lưu, như màn hồ sơ vừa tải."""
    shown = email or (await client.get(ME)).json().get("email") or "chua-co@example.com"
    return await client.post(
        f"{EMAIL_API}/request", json={"current_password": password, "email": shown}
    )


async def verify_code(client, code: str):
    return await client.post(f"{EMAIL_API}/verify", json={"otp": code})


async def verified_member_email(client, phone: str, email: str) -> None:
    """Đặt email cho hồ sơ và xác minh bằng mã thử."""
    await set_email(client, email)
    await age_otp_codes(phone)
    r = await request_code(client)
    assert r.status_code == 202, r.text
    r = await verify_code(client, r.json()["test_otp"])
    assert r.status_code == 204, r.text
    await age_otp_codes(phone)


def code_of(r) -> str:
    return r.json()["detail"]["code"]


@pytest.fixture
def smtp_on(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_USER", "san@gmail.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "x")


async def test_member_verifies_profile_email(admin):
    async with linked_member(admin) as (c, _, code, phone):
        since = await last_audit_id()
        email = new_email()
        me = await set_email(c, email)
        assert (me["email_verified"], me["recovery_email_ready"]) == (False, False)
        assert me["has_password"] is True and me["email_code_ready"] is True
        await age_otp_codes(phone)
        r = await request_code(c)
        assert r.status_code == 202, r.text
        assert r.json()["resend_after"] == settings.OTP_RESEND_SECONDS
        r = await verify_code(c, r.json()["test_otp"])
        assert r.status_code == 204, r.text
        me = (await c.get(ME)).json()
        assert (me["email"], me["email_verified"], me["recovery_email_ready"]) == (
            email,
            True,
            True,
        )
        # Lưu ô khác: giữ dấu xác minh, response của PUT cũng trả hai cờ
        me = (await c.put(ME, json=body_of(me, nickname="Lan"))).json()
        assert me["email_verified"] is True and me["recovery_email_ready"] is True
    async with SessionLocal() as s:
        row = await s.scalar(
            select(AuditLog).where(
                AuditLog.id > since,
                AuditLog.action == "member.email_verified",
                AuditLog.entity_code == code,
            )
        )
    assert row is not None and email not in str(row.detail)  # nhật ký chỉ có email che


@pytest.mark.parametrize("change", ["upper", "other", "remove"])
async def test_changing_email_drops_verification(admin, change):
    async with linked_member(admin) as (c, _, _, phone):
        email = new_email()
        await verified_member_email(c, phone, email)
        new = {"upper": email.upper(), "other": new_email(), "remove": None}[change]
        me = await set_email(c, new)
        assert (me["email_verified"], me["recovery_email_ready"]) == (False, False)


async def test_code_is_bound_to_the_address_it_was_sent_to(admin):
    async with linked_member(admin) as (c, customer_id, _, phone):
        await set_email(c, new_email())
        await age_otp_codes(phone)
        otp = (await request_code(c)).json()["test_otp"]
        await set_email(c, new_email())
        r = await verify_code(c, otp)
        assert r.status_code == 400 and code_of(r) == "E-AUTH-15"
        async with SessionLocal() as s:
            customer = await s.get(Customer, customer_id)
            assert customer.email_verified_at is None


async def test_stale_screen_does_not_send_a_code_elsewhere(admin):
    async with linked_member(admin) as (c, _, _, phone):
        shown, saved = new_email(), new_email()
        await set_email(c, shown)
        await set_email(c, saved)
        await age_otp_codes(phone)
        r = await request_code(c, email=shown)
        assert r.status_code == 409 and code_of(r) == "E-AUTH-39"
        assert (await request_code(c, email=saved)).status_code == 202


async def test_wrong_password_is_refused_and_limited(admin):
    async with linked_member(admin) as (c, _, _, phone):
        await set_email(c, new_email())
        await age_otp_codes(phone)
        for _ in range(5):
            r = await request_code(c, "SaiMatKhau1")
            assert r.status_code == 400 and code_of(r) == "E-AUTH-28"
        # Hết lượt thử: mật khẩu đúng cũng phải chờ -> không dò mật khẩu qua đường này
        r = await request_code(c)
        assert r.status_code == 429 and code_of(r) == "E-SEC-5"
        # Đường đổi mật khẩu dùng chung bộ đếm
        r = await c.post(
            f"{API}/auth/password/change",
            json={"new_password": "MatKhauMoi9", "current_password": CUSTOMER_PASSWORD},
        )
        assert r.status_code == 429 and code_of(r) == "E-SEC-5"
        async with SessionLocal() as s:
            rows = await s.scalars(
                select(OtpCode).where(
                    OtpCode.phone == phone, OtpCode.purpose == OtpPurpose.EMAIL_VERIFY
                )
            )
            assert list(rows) == []


async def test_wrong_code_then_dead(admin):
    async with linked_member(admin) as (c, _, _, phone):
        await set_email(c, new_email())
        await age_otp_codes(phone)
        otp = (await request_code(c)).json()["test_otp"]
        bad = f"{(int(otp) + 1) % 10**6:06d}"
        for left in range(settings.OTP_MAX_ATTEMPTS - 1, -1, -1):
            r = await verify_code(c, bad)
            assert code_of(r) == "E-AUTH-14" and r.json()["detail"]["attempts_left"] == left
        assert code_of(await verify_code(c, otp)) == "E-AUTH-15"


async def test_code_of_another_member_does_not_work(admin):
    async with linked_member(admin) as (a, _, _, phone_a), linked_member(admin) as (b, _, _, _):
        await set_email(a, new_email())
        await set_email(b, new_email())
        await age_otp_codes(phone_a)
        otp = (await request_code(a)).json()["test_otp"]
        assert code_of(await verify_code(b, otp)) == "E-AUTH-15"


async def test_verification_code_cannot_reset_the_password(admin, anon):
    async with linked_member(admin) as (c, _, _, phone):
        await set_email(c, new_email())
        await age_otp_codes(phone)
        otp = (await request_code(c)).json()["test_otp"]
        r = await anon.post(f"{API}/auth/password-reset/verify", json={"phone": phone, "otp": otp})
        assert r.status_code == 400 and code_of(r) == "E-AUTH-15"


async def test_states_that_cannot_ask_for_a_code(admin):
    async with linked_member(admin) as (c, _, _, phone):
        assert code_of(await request_code(c)) == "E-AUTH-36"  # chưa nhập email
        await verified_member_email(c, phone, new_email())
        r = await request_code(c)
        assert r.status_code == 409 and code_of(r) == "E-AUTH-37"  # đã xác minh


async def test_google_only_account_uses_its_google_email(admin):
    async with linked_member(admin) as (c, _, _, phone):
        async with SessionLocal() as s:
            await s.execute(
                update(User)
                .where(User.phone == phone)
                .values(hashed_password=None, google_sub=f"g-{phone}", google_email="g@gmail.com")
            )
            await s.commit()
        me = await set_email(c, new_email())
        assert (me["email_verified"], me["recovery_email_ready"]) == (False, True)
        assert me["has_password"] is False
        r = await request_code(c)
        assert r.status_code == 409 and code_of(r) == "E-AUTH-35"


async def test_only_signed_in_members(anon, staff):
    assert (await request_code(anon)).status_code == 401
    assert (await verify_code(anon, "123456")).status_code == 401
    assert (await request_code(staff)).status_code == 401
    async with new_customer() as c:  # SĐT chưa xác minh -> chưa là hội viên
        assert code_of(await request_code(c)) == "E-HV-8"
        assert code_of(await verify_code(c, "123456")) == "E-HV-8"


async def test_resend_too_soon(admin):
    async with linked_member(admin) as (c, _, _, phone):
        await set_email(c, new_email())
        await age_otp_codes(phone)
        assert (await request_code(c)).status_code == 202
        r = await request_code(c)
        assert r.status_code == 429 and code_of(r) == "E-AUTH-13"


async def test_a_reset_code_delays_the_verification_code(admin, anon):
    """Chiều ngược lại vẫn đếm: chỉ chính chủ thấy, và giữ số thư của một SĐT có trần."""
    async with linked_member(admin) as (c, _, _, phone):
        await set_email(c, new_email())
        await age_otp_codes(phone)
        r = await anon.post(f"{API}/auth/password-reset/request", json={"phone": phone})
        assert r.status_code == 202
        r = await request_code(c)
        assert r.status_code == 429 and code_of(r) == "E-AUTH-13"


async def test_no_email_channel(admin, monkeypatch):
    async with linked_member(admin) as (c, _, _, phone):
        await set_email(c, new_email())
        await age_otp_codes(phone)
        monkeypatch.setattr(settings, "OTP_TEST_MODE", False)
        assert (await c.get(ME)).json()["email_code_ready"] is False
        r = await request_code(c)
        assert r.status_code == 503 and code_of(r) == "E-AUTH-38"


async def test_mail_job_gets_a_masked_code(admin, smtp_on, monkeypatch):
    async with linked_member(admin) as (c, _, _, phone):
        email = new_email()
        await set_email(c, email)
        await age_otp_codes(phone)
        monkeypatch.setattr(settings, "OTP_TEST_MODE", False)
        ENQUEUED_JOBS.clear()
        r = await request_code(c)
        assert r.status_code == 202 and r.json()["test_otp"] is None
        [(job, (code_id, otp))] = ENQUEUED_JOBS
        assert job == "send_email_otp"
        assert re.fullmatch(r"\d{6}", otp) and "******" in repr(otp)
        async with SessionLocal() as s:
            row = await s.get(OtpCode, code_id)
        assert (row.email, row.purpose) == (email, OtpPurpose.EMAIL_VERIFY)
        minutes = (row.expires_at - row.created_at).total_seconds() / 60
        assert round(minutes) == settings.EMAIL_OTP_TTL_MINUTES


async def test_daily_mail_limit(admin, smtp_on, monkeypatch):
    async with linked_member(admin) as (c, _, _, phone):
        await set_email(c, new_email())
        await age_otp_codes(phone)
        monkeypatch.setattr(settings, "EMAIL_MAX_PER_DAY", 0)
        r = await request_code(c)
        assert r.status_code == 503 and code_of(r) == "E-AUTH-38"
