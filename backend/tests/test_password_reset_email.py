"""Quên mật khẩu bằng mã qua email, qua API thật (cần DB). Luật không cần DB: test_email_rules."""

import logging
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update

from app.core.audit import AuditLog
from app.core.config import settings
from app.core.db import SessionLocal
from app.modules.auth import otp as otp_service
from app.modules.auth.models import OtpCode, OtpPurpose, User
from app.modules.members.models import Customer
from tests.conftest import (
    API,
    CUSTOMER_PASSWORD,
    ENQUEUED_JOBS,
    _client,
    age_otp_codes,
    extra_admin,
    idem,
    new_customer,
    sign_in,
    unique_phone,
)
from tests.helpers_web import WEB, web_calendar
from tests.test_email_verify import new_email, set_email, verified_member_email
from tests.test_member_area import linked_member
from tests.test_password_reset import NEW_PASSWORD, RESET, request_code, verify_code


@pytest.fixture
def smtp_only(monkeypatch):
    """Như production sau khi dán mật khẩu ứng dụng: có email, chưa có Zalo, không chế độ thử.

    Trả hàm bật: dựng dữ liệu cần mã thử trước rồi mới gọi."""

    def turn_on() -> None:
        monkeypatch.setattr(settings, "SMTP_USER", "san@gmail.com")
        monkeypatch.setattr(settings, "SMTP_PASSWORD", "mat-khau-ung-dung")
        monkeypatch.setattr(settings, "OTP_TEST_MODE", False)
        assert settings.zalo_configured is False
        ENQUEUED_JOBS.clear()

    return turn_on


async def update_user(phone: str, **values) -> None:
    async with SessionLocal() as s:
        await s.execute(update(User).where(User.phone == phone).values(**values))
        await s.commit()


async def user_of(phone: str) -> User:
    async with SessionLocal() as s:
        return await s.scalar(select(User).where(User.phone == phone))


def mailed_code() -> str:
    [(job, (_, code))] = ENQUEUED_JOBS
    assert job == "send_email_otp"
    return str(code)


async def confirm(client, token: str):
    return await client.post(
        f"{RESET}/confirm", json={"reset_token": token, "password": NEW_PASSWORD}
    )


async def reset_by_mail(client, phone: str) -> None:
    r = await request_code(client, phone)
    assert r.status_code == 202 and r.json()["test_otp"] is None
    r = await verify_code(client, phone, mailed_code())
    assert r.status_code == 200, r.text
    r = await confirm(client, r.json()["reset_token"])
    assert r.status_code == 204, r.text


async def request_by(client, phone: str, channel: str | None):
    return await client.post(f"{RESET}/request", json={"phone": phone, "channel": channel})


def turn_on_zalo(monkeypatch) -> None:
    for name in ("ZALO_APP_ID", "ZALO_SECRET_KEY", "ZALO_REFRESH_TOKEN", "ZALO_TEMPLATE_OTP"):
        monkeypatch.setattr(settings, name, "x")


def answer(r) -> tuple:
    headers = {k: v for k, v in r.headers.items() if k != "x-request-id"}
    return r.status_code, r.text, headers


# ------------------------------------------------------------------ luồng đúng


async def test_member_resets_password_by_mail(admin, anon, smtp_only):
    async with linked_member(admin) as (c, customer_id, _, phone):
        email = new_email()
        await verified_member_email(c, phone, email)
        # Hội viên do sân tạo, chưa từng xác minh SĐT, còn mật khẩu ban đầu
        await update_user(
            phone,
            phone_verified_at=None,
            member_account_at=datetime.now(UTC),
            must_change_password=True,
        )
        smtp_only()
        await reset_by_mail(anon, phone)

        user = await user_of(phone)
        assert user.phone_verified_at is None  # E-6: giữ hộp thư không phải giữ SĐT
        assert user.must_change_password is False
        assert (await c.get(f"{API}/auth/me")).status_code == 401  # phiên cũ bị đăng xuất
        async with SessionLocal() as s:
            row = await s.scalar(select(OtpCode).where(OtpCode.email == email).limit(1))
            assert row is not None and row.phone == phone
            assert (await s.get(Customer, customer_id)).email_verified_at is not None
    async with _client() as fresh:
        assert (await sign_in(fresh, phone, CUSTOMER_PASSWORD)).status_code == 401
        assert (await sign_in(fresh, phone, NEW_PASSWORD)).status_code == 200


async def test_google_email_reset_does_not_create_a_member(anon, smtp_only):
    """SĐT chưa xác minh + Google: đặt lại qua email không nâng thành hội viên."""
    phone = unique_phone()
    async with new_customer(phone):
        await update_user(phone, google_sub=f"g-{phone}", google_email="khach@gmail.com")
    smtp_only()
    await reset_by_mail(anon, phone)
    assert (await user_of(phone)).phone_verified_at is None
    async with SessionLocal() as s:
        assert await s.scalar(select(func.count()).where(Customer.phone == phone)) == 0


async def test_code_dies_when_the_email_is_removed(admin, anon, smtp_only):
    async with linked_member(admin) as (c, _, _, phone):
        await verified_member_email(c, phone, new_email())
        smtp_only()
        await request_code(anon, phone)
        r = await verify_code(anon, phone, mailed_code())
        await set_email(c, None)
        r = await confirm(anon, r.json()["reset_token"])
        assert r.status_code == 400 and r.json()["detail"]["code"] == "E-AUTH-16"


async def test_admin_password_reset_cuts_off_the_verified_email(admin, anon, smtp_only):
    """E-13: người từng vào tài khoản gắn email của họ -> sân đặt lại mật khẩu là họ hết đường."""
    async with linked_member(admin) as (c, customer_id, code, phone):
        email = new_email()
        await verified_member_email(c, phone, email)
        smtp_only()
        await request_code(anon, phone)
        token = (await verify_code(anon, phone, mailed_code())).json()["reset_token"]
        await age_otp_codes(phone)
        ENQUEUED_JOBS.clear()
        await request_code(anon, phone)
        pending = mailed_code()  # mã thứ hai còn chưa nhập

        r = await admin.post(
            f"{API}/members/{code}/password", json={"password": "MatKhauSan1"}, headers=idem()
        )
        assert r.status_code == 200, r.text
        async with SessionLocal() as s:
            profile = await s.get(Customer, customer_id)
            log = await s.scalar(
                select(AuditLog)
                .where(AuditLog.action == "member.password_reset", AuditLog.entity_code == code)
                .order_by(AuditLog.id.desc())
                .limit(1)
            )
        assert (profile.email, profile.email_verified_at) == (email, None)  # chỉ gỡ dấu, giữ email
        assert "Xác minh email" in [x["field"] for x in log.detail["changes"]]
        assert email not in str(log.detail)

        # Token và mã đã gửi tới email đó không đặt lại được mật khẩu nữa
        assert (await confirm(anon, token)).json()["detail"]["code"] == "E-AUTH-16"
        r = await verify_code(anon, phone, pending)
        r = await confirm(anon, r.json()["reset_token"])
        assert r.json()["detail"]["code"] == "E-AUTH-16"
        # Xin mã mới: trả lời như thường nhưng không gửi thư
        await age_otp_codes(phone)
        ENQUEUED_JOBS.clear()
        assert (await request_code(anon, phone)).status_code == 202
        assert ENQUEUED_JOBS == []


# ------------------------------------------------------------------ không dò được tài khoản (E-2)


async def test_every_kind_of_phone_gets_identical_answers(admin, anon, smtp_only):
    async with (
        linked_member(admin) as (verified, _, _, verified_phone),
        linked_member(admin) as (unverified, _, _, unverified_phone),
        linked_member(admin) as (_, _, _, no_email_phone),
        extra_admin("Admin@12345") as (_, admin_phone),
    ):
        await verified_member_email(verified, verified_phone, new_email())
        await set_email(unverified, new_email())
        phones = {
            "verified": verified_phone,
            "unverified": unverified_phone,
            "no email": no_email_phone,
            "admin": admin_phone,
            "no account": unique_phone(),
        }
        smtp_only()
        seen, expiry = {}, {}
        for kind, phone in phones.items():
            await age_otp_codes(phone)
            ENQUEUED_JOBS.clear()
            answers = [answer(await request_code(anon, phone))]
            assert len(ENQUEUED_JOBS) == (1 if kind == "verified" else 0), kind
            for _ in range(settings.OTP_MAX_ATTEMPTS + 1):  # sai tới hết lượt, thêm một lần
                answers.append(answer(await verify_code(anon, phone, "000000")))
            seen[kind] = answers
            async with SessionLocal() as s:
                row = await s.scalar(
                    select(OtpCode).where(
                        OtpCode.phone == phone, OtpCode.purpose == OtpPurpose.PASSWORD_RESET
                    )
                )
            expiry[kind] = round((row.expires_at - row.created_at).total_seconds())
        assert [a[0] for a in seen["verified"]] == [202] + [400] * 6
        for kind, answers in seen.items():
            assert answers == seen["verified"], kind
        assert set(expiry.values()) == {settings.EMAIL_OTP_TTL_MINUTES * 60}


@pytest.mark.parametrize("kind", ["unverified", "admin"])
async def test_right_code_is_useless_for_accounts_that_got_no_mail(admin, anon, smtp_only, kind):
    async with (
        linked_member(admin) as (c, _, _, member_phone),
        extra_admin("Admin@12345") as (_, admin_phone),
    ):
        await set_email(c, new_email())
        phone = member_phone if kind == "unverified" else admin_phone
        await age_otp_codes(phone)
        smtp_only()
        assert (await request_code(anon, phone)).status_code == 202
        async with SessionLocal() as s:  # giả sử đoán trúng mã
            await s.execute(
                update(OtpCode)
                .where(OtpCode.phone == phone, OtpCode.purpose == OtpPurpose.PASSWORD_RESET)
                .values(code_hash=otp_service.hash_otp("123456"))
            )
            await s.commit()
        r = await verify_code(anon, phone, "123456")
        assert r.status_code == 400 and r.json()["detail"]["code"] == "E-AUTH-14"


async def test_daily_limit_sends_nothing_but_answers_the_same(
    admin, anon, smtp_only, monkeypatch, caplog
):
    async with linked_member(admin) as (c, _, _, phone):
        email = new_email()
        await verified_member_email(c, phone, email)
        smtp_only()
        monkeypatch.setattr(settings, "EMAIL_MAX_PER_DAY", 1)  # mã xác minh ở trên đã tính một thư
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            limited = await request_code(anon, phone)
        assert ENQUEUED_JOBS == []
        # Chỉ log của app: httpx của chính test ghi cả URL có SĐT
        logged = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("app."))
        assert "EMAIL_MAX_PER_DAY" in logged
        assert email not in logged and phone not in logged
        assert answer(limited) == answer(await request_code(anon, unique_phone()))


@pytest.mark.parametrize(
    ("limit", "window"), [("OTP_MAX_PER_HOUR", 3600), ("OTP_MAX_PER_DAY", 86_400)]
)
async def test_limits_per_phone_do_not_tell_who_just_verified_an_email(
    admin, anon, smtp_only, monkeypatch, limit, window
):
    """E-14: đếm cả dòng mồi, không đếm mã xác minh email – cùng số lượt, cùng thời gian chờ."""
    async with linked_member(admin) as (c, _, _, phone):
        await verified_member_email(c, phone, new_email())
        async with SessionLocal() as s:  # vừa xác minh xong
            await s.execute(
                update(OtpCode)
                .where(OtpCode.phone == phone, OtpCode.purpose == OtpPurpose.EMAIL_VERIFY)
                .values(created_at=datetime.now(UTC))
            )
            await s.commit()
        smtp_only()
        for name in ("OTP_MAX_PER_HOUR", "OTP_MAX_PER_DAY"):
            monkeypatch.setattr(settings, name, 3 if name == limit else 1000)
        seen = []
        for number in (phone, unique_phone()):
            # Lần đầu với hạn 60 giây bình thường, các lần sau bỏ chờ
            assert (await request_code(anon, number)).status_code == 202
            with monkeypatch.context() as no_wait:
                no_wait.setattr(settings, "OTP_RESEND_SECONDS", 0)
                for _ in range(2):
                    assert (await request_code(anon, number)).status_code == 202
                r = await request_code(anon, number)
            detail = r.json()["detail"]
            assert window - 60 < detail.pop("retry_after") <= window
            seen.append((r.status_code, detail))
        assert seen[0] == seen[1]
        assert (seen[0][0], seen[0][1]["code"]) == (429, "E-AUTH-13")
        assert len(ENQUEUED_JOBS) == 3


async def test_quota_counts_only_mail_of_the_last_24_hours(admin, monkeypatch):
    async with linked_member(admin) as (c, _, _, phone):
        await verified_member_email(c, phone, new_email())
        async with SessionLocal() as s:
            sent = await s.scalar(
                select(func.count()).where(
                    OtpCode.email.is_not(None),
                    OtpCode.created_at > datetime.now(UTC) - timedelta(days=1),
                )
            )
            monkeypatch.setattr(settings, "EMAIL_MAX_PER_DAY", sent)
            assert await otp_service.email_quota_left(s) is False
            # Một thư quá 24 giờ -> còn đúng một lượt
            await s.execute(
                update(OtpCode)
                .where(OtpCode.phone == phone, OtpCode.email.is_not(None))
                .values(created_at=datetime.now(UTC) - timedelta(days=2))
            )
            await s.commit()
            assert await otp_service.email_quota_left(s) is True


# ------------------------------------------------------------------ không mở kênh SĐT (E-7)


async def test_email_does_not_open_registration_or_online_booking(anon, customer, smtp_only):
    smtp_only()
    r = await anon.post(
        f"{API}/auth/register/request",
        json={"full_name": "A", "phone": unique_phone(), "password": CUSTOMER_PASSWORD},
    )
    assert r.status_code == 503 and r.json()["detail"]["code"] == "E-AUTH-23"
    me = (await customer.get(f"{API}/auth/me")).json()
    assert me["phone_otp_ready"] is False
    own_phone = me["phone"]
    r = await customer.post(f"{API}/auth/phone/request", json={"phone": own_phone})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "E-AUTH-24"
    r = await anon.post(f"{WEB}/phone/request", json={"phone": unique_phone()})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "E-WEB-5"
    assert (await web_calendar(anon)).json()["online_enabled"] is False
    assert ENQUEUED_JOBS == []


async def test_zalo_stays_the_way_for_accounts_without_email(admin, anon, smtp_only, monkeypatch):
    async with linked_member(admin) as (_, _, _, phone):
        await age_otp_codes(phone)
        smtp_only()
        for name in ("ZALO_APP_ID", "ZALO_SECRET_KEY", "ZALO_REFRESH_TOKEN", "ZALO_TEMPLATE_OTP"):
            monkeypatch.setattr(settings, name, "x")
        assert (await request_code(anon, phone)).status_code == 202
        assert [job for job, _ in ENQUEUED_JOBS] == ["send_zalo_otp"]


# ------------------------------------------------------------------ chế độ thử


@pytest.fixture
def smtp_in_test_mode(monkeypatch):
    """Như link dev sau khi dán SMTP: gửi được thư thật mà vẫn bật chế độ thử (chưa có Zalo).

    Trả hàm bật: dựng dữ liệu cần mã thử trước rồi mới gọi."""

    def turn_on() -> None:
        monkeypatch.setattr(settings, "SMTP_USER", "san@gmail.com")
        monkeypatch.setattr(settings, "SMTP_PASSWORD", "x")
        assert settings.OTP_TEST_MODE is True
        ENQUEUED_JOBS.clear()

    return turn_on


async def test_test_mode_does_not_show_a_code_that_was_mailed(admin, anon, smtp_in_test_mode):
    async with linked_member(admin) as (c, _, _, phone):
        await verified_member_email(c, phone, new_email())
        smtp_in_test_mode()
        r = await request_code(anon, phone)
        assert r.status_code == 202 and r.json()["test_otp"] is None
        assert (await verify_code(anon, phone, mailed_code())).status_code == 200


async def test_test_mode_email_channel_answers_the_same_for_every_phone(
    admin, anon, smtp_in_test_mode
):
    async with (
        linked_member(admin) as (verified, _, _, verified_phone),
        linked_member(admin) as (_, _, _, no_email_phone),
        extra_admin("Admin@12345") as (_, admin_phone),
    ):
        await verified_member_email(verified, verified_phone, new_email())
        smtp_in_test_mode()
        answers, jobs = [], []
        for phone in (verified_phone, no_email_phone, admin_phone, unique_phone()):
            await age_otp_codes(phone)
            ENQUEUED_JOBS.clear()
            answers.append(answer(await request_by(anon, phone, "email")))
            jobs.append([job for job, _ in ENQUEUED_JOBS])
        assert answers[0][0] == 202
        assert all(a == answers[0] for a in answers)
        assert jobs == [["send_email_otp"], [], [], []]


async def test_test_mode_still_shows_codes_sent_to_a_phone(admin, anon, smtp_in_test_mode):
    async with linked_member(admin) as (c, _, _, phone):
        await verified_member_email(c, phone, new_email())
        smtp_in_test_mode()
        r = await request_by(anon, phone, "phone")
        assert (await verify_code(anon, phone, r.json()["test_otp"])).status_code == 200
    r = await anon.post(f"{WEB}/phone/request", json={"phone": unique_phone()})
    assert r.status_code == 202 and r.json()["test_otp"] is not None
    assert ENQUEUED_JOBS == []


# ------------------------------------------------------------------ khách chọn kênh (K-1 … K-5)


async def test_public_channel_list(anon, monkeypatch, smtp_only):
    url = f"{RESET}/channels"
    assert (await anon.get(url)).json() == {"email": True, "phone": True}  # chế độ thử
    smtp_only()
    assert (await anon.get(url)).json() == {"email": True, "phone": False}
    turn_on_zalo(monkeypatch)
    assert (await anon.get(url)).json() == {"email": True, "phone": True}
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "")
    assert (await anon.get(url)).json() == {"email": False, "phone": True}


@pytest.mark.parametrize("channel", ["email", "phone"])
async def test_each_channel_answers_the_same_for_every_kind_of_phone(
    admin, anon, smtp_only, monkeypatch, channel
):
    async with (
        linked_member(admin) as (verified, _, _, verified_phone),
        linked_member(admin) as (_, _, _, no_email_phone),
        extra_admin("Admin@12345") as (_, admin_phone),
    ):
        await verified_member_email(verified, verified_phone, new_email())
        smtp_only()
        turn_on_zalo(monkeypatch)
        seen, jobs, expiry = [], [], set()
        for phone in (verified_phone, no_email_phone, admin_phone, unique_phone()):
            await age_otp_codes(phone)
            ENQUEUED_JOBS.clear()
            answers = [answer(await request_by(anon, phone, channel))]
            jobs.append([job for job, _ in ENQUEUED_JOBS])
            for _ in range(settings.OTP_MAX_ATTEMPTS + 1):
                answers.append(answer(await verify_code(anon, phone, "000000")))
            seen.append(answers)
            async with SessionLocal() as s:
                row = await s.scalar(
                    select(OtpCode).where(
                        OtpCode.phone == phone, OtpCode.purpose == OtpPurpose.PASSWORD_RESET
                    )
                )
            expiry.add(round((row.expires_at - row.created_at).total_seconds()))
        assert seen[0][0][0] == 202
        assert all(answers == seen[0] for answers in seen)
        assert expiry == {settings.EMAIL_OTP_TTL_MINUTES * 60}
        sent = {
            "email": [["send_email_otp"], [], [], []],
            "phone": [["send_zalo_otp"], ["send_zalo_otp"], ["send_zalo_otp"], []],
        }
        assert jobs == sent[channel]


@pytest.mark.parametrize(("channel", "proves_phone"), [("phone", True), ("email", False)])
async def test_only_a_code_sent_to_the_phone_proves_the_phone(
    admin, anon, smtp_only, monkeypatch, channel, proves_phone
):
    """K-5: tài khoản có email mà chọn SĐT thì đặt lại xong là đã xác minh SĐT."""
    async with linked_member(admin) as (c, _, _, phone):
        await verified_member_email(c, phone, new_email())
        await update_user(phone, phone_verified_at=None, member_account_at=datetime.now(UTC))
        smtp_only()
        turn_on_zalo(monkeypatch)
        assert (await request_by(anon, phone, channel)).status_code == 202
        [(_, (_, code))] = ENQUEUED_JOBS
        r = await verify_code(anon, phone, str(code))
        assert (await confirm(anon, r.json()["reset_token"])).status_code == 204
        assert ((await user_of(phone)).phone_verified_at is not None) is proves_phone


async def test_channels_share_the_resend_limit_and_replace_each_other(admin, anon, monkeypatch):
    async with linked_member(admin) as (c, _, _, phone):
        await verified_member_email(c, phone, new_email())
        first = (await request_by(anon, phone, "email")).json()["test_otp"]
        r = await request_by(anon, phone, "phone")
        assert r.status_code == 429 and r.json()["detail"]["code"] == "E-AUTH-13"
        # Đổi kênh bị chặn thì mã trước vẫn dùng được; đổi được rồi thì mã trước hết hiệu lực
        monkeypatch.setattr(settings, "OTP_RESEND_SECONDS", 0)
        second = (await request_by(anon, phone, "phone")).json()["test_otp"]
        if first != second:
            r = await verify_code(anon, phone, first)
            assert r.json()["detail"]["code"] == "E-AUTH-14"
        assert (await verify_code(anon, phone, second)).status_code == 200


async def test_channel_that_cannot_send_is_503_for_every_phone(admin, anon, smtp_only):
    async with linked_member(admin) as (_, _, _, phone):
        await age_otp_codes(phone)
        smtp_only()
        answers = [answer(await request_by(anon, p, "phone")) for p in (phone, unique_phone())]
        assert answers[0] == answers[1] and answers[0][0] == 503


async def test_unknown_channel_is_422(anon):
    assert (await request_by(anon, unique_phone(), "sms")).status_code == 422


async def test_old_pages_without_a_channel_still_work(anon, admin, smtp_only):
    async with linked_member(admin) as (c, _, _, phone):
        await verified_member_email(c, phone, new_email())
        smtp_only()
        assert (await request_code(anon, phone)).status_code == 202
        mailed_code()
