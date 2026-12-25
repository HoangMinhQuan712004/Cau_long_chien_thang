"""Luật xác minh email + quên mật khẩu qua email, không cần DB (phiên giả).

Chạy riêng: ``pytest --noconftest tests/test_email_rules.py``. Luồng API thật có DB ở
``test_email_verify.py`` và ``test_password_reset_email.py``.
"""

from datetime import UTC, datetime, timedelta
from functools import cache
from types import SimpleNamespace

import pytest
from sqlalchemy.dialects import postgresql

from app.core import ratelimit
from app.core.audit import AuditActor
from app.core.config import settings
from app.core.errors import AppError
from app.core.security import hash_password
from app.modules.auth import (
    account_email,
    account_router,
    membership,
    otp,
    recovery,
    registration,
)
from app.modules.auth import api as auth_api
from app.modules.auth import phone as phone_link
from app.modules.auth import router as auth_router
from app.modules.auth.models import OtpPurpose, Role, User
from app.modules.auth.schemas import PasswordChangeIn, user_out
from app.modules.members import api as members
from app.modules.members import manage, self_service
from app.modules.members.models import Customer
from tests.stub_session import StubSession

PHONE = "0987654321"
EMAIL = "Lan@gmail.com"
GOOGLE_EMAIL = "lan.google@gmail.com"
PASSWORD = "MatKhauCu1"
NEW_PASSWORD = "MatKhauMoi9"
ACTOR = AuditActor(type="customer", id=1, label="Lan")
VERIFIED = datetime(2026, 12, 1, tzinfo=UTC)


def customer(**changes) -> Customer:
    values = {
        "id": 5,
        "kind": "member",
        "member_code": "HV0005",
        "full_name": "Lan",
        "phone": PHONE,
        "email": EMAIL,
        "email_verified_at": VERIFIED,
        "show_on_records": False,
        "version": 1,
        **changes,
    }
    return Customer(**values)


@cache
def password_hash() -> str:
    return hash_password(PASSWORD)


def account(**changes) -> User:
    values = {
        "id": 1,
        "phone": PHONE,
        "full_name": "Lan",
        "role": Role.MEMBER,
        "is_active": True,
        "phone_verified_at": VERIFIED,
        "hashed_password": password_hash(),
        "must_change_password": False,
        "token_version": 0,
        **changes,
    }
    return User(**values)


@pytest.fixture
def profile(monkeypatch):
    """Hồ sơ hội viên của tài khoản; đổi ``email`` / ``email_verified`` ngay trong test."""
    state = SimpleNamespace(member=True, email=EMAIL, email_verified=True)

    async def member_profile_id(_session, user):
        return 5 if state.member and user.role == Role.MEMBER else None

    async def get_self_profile(_session, _customer_id):
        return state

    monkeypatch.setattr(membership, "member_profile_id", member_profile_id)
    monkeypatch.setattr(members, "get_self_profile", get_self_profile)
    return state


# ------------------------------------------------------------------ hồ sơ: đổi email mất dấu (E-5)


async def save(monkeypatch, c: Customer, **changes) -> None:
    async def member(_session, _customer_id, lock=False):
        assert lock
        return c

    async def rename(*_args):
        return 0

    monkeypatch.setattr(self_service, "_member", member)
    monkeypatch.setattr(self_service.engine, "rename_customer", rename)
    data = {
        "full_name": c.full_name,
        "nickname": None,
        "email": c.email,
        "tier": None,
        "racket": None,
        "show_on_records": False,
        "version": c.version,
        **changes,
    }
    await self_service.update_profile(StubSession(), c.id, self_service.SelfUpdate(**data), ACTOR)


@pytest.mark.parametrize("email", ["khac@gmail.com", EMAIL.lower(), None, "  "])
async def test_changing_or_removing_email_drops_verification(monkeypatch, email):
    c = customer()
    await save(monkeypatch, c, email=email)
    assert c.email != EMAIL and c.email_verified_at is None


async def test_other_changes_keep_verification(monkeypatch):
    c = customer()
    await save(monkeypatch, c, full_name="Lan Anh", email=f" {EMAIL} ")
    assert c.full_name == "Lan Anh" and c.email_verified_at == VERIFIED


@pytest.mark.parametrize(
    ("current", "marked"),
    [(EMAIL, True), (EMAIL.lower(), False), ("khac@gmail.com", False), (None, False)],
)
async def test_only_the_address_that_got_the_code_is_marked(monkeypatch, current, marked):
    c = customer(email=current, email_verified_at=None)

    async def member(_session, _customer_id, lock=False):
        assert lock  # khóa dòng: không chen được một lần đổi email giữa lúc so và lúc ghi
        return c

    monkeypatch.setattr(self_service, "_member", member)
    assert await members.mark_email_verified(StubSession(), 5, EMAIL, ACTOR) is marked
    assert (c.email_verified_at is not None) is marked


# ------------------------------------------------------------------ email nhận mã (E-3)


async def test_verified_profile_email_comes_first(profile):
    user = account(google_sub="g", google_email=GOOGLE_EMAIL)
    assert await account_email.recovery_email(StubSession(), user) == EMAIL


async def test_google_email_when_profile_email_is_not_verified(profile):
    profile.email_verified = False
    user = account(google_sub="g", google_email=GOOGLE_EMAIL)
    assert await account_email.recovery_email(StubSession(), user) == GOOGLE_EMAIL


async def test_unverified_email_is_never_used(profile):
    profile.email_verified = False
    assert await account_email.recovery_email(StubSession(), account()) is None


async def test_google_email_without_a_linked_google_account_is_not_used(profile):
    profile.email = None
    profile.email_verified = False
    user = account(google_sub=None, google_email=GOOGLE_EMAIL)
    assert await account_email.recovery_email(StubSession(), user) is None


@pytest.mark.parametrize("role", [Role.ADMIN, Role.STAFF])
async def test_admin_and_staff_have_no_recovery_email(profile, role):
    user = account(role=role, google_sub="g", google_email=GOOGLE_EMAIL)
    assert await account_email.recovery_email(StubSession(), user) is None


# ------------------------------------------------------------------ xin mã xác minh (E-4)


@pytest.fixture
def counters(monkeypatch):
    """Bộ đếm giới hạn trống, trong bộ nhớ, đồng hồ đứng yên."""
    monkeypatch.setattr(ratelimit, "_backend", ratelimit.MemoryBackend())
    monkeypatch.setattr(ratelimit, "_clock", lambda: 1_000_000.0)


@pytest.fixture
def issued(monkeypatch, counters):
    """Ghi lại các lần phát mã; kênh email bật, còn hạn mức."""
    calls: list[dict] = []

    async def issue(_session, purpose, phone, user_id, _ip, *, email=None, ttl_minutes=None):
        calls.append(
            {"purpose": purpose, "phone": phone, "user_id": user_id, "email": email}
            | {"ttl": ttl_minutes}
        )
        return otp.IssuedCode(7, "482913", 60, email)

    async def deliver(*_args, **_kwargs): ...

    async def quota(_session) -> bool:
        return True

    monkeypatch.setattr(otp, "issue", issue)
    monkeypatch.setattr(otp, "deliver", deliver)
    monkeypatch.setattr(otp, "email_quota_left", quota)
    monkeypatch.setattr(settings, "SMTP_USER", "san@gmail.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "x")
    monkeypatch.setattr(settings, "OTP_TEST_MODE", False)
    return calls


async def refused(user: User, password: str = PASSWORD, email: str = EMAIL) -> str:
    with pytest.raises(AppError) as caught:
        await account_email.request_code(StubSession(), user, password, email, None)
    return caught.value.code


async def test_code_goes_to_the_profile_email(profile, issued):
    profile.email_verified = False
    sent = await account_email.request_code(StubSession(), account(), PASSWORD, EMAIL, None)
    assert sent.test_otp is None  # ngoài chế độ thử không bao giờ trả mã
    assert issued == [
        {
            "purpose": OtpPurpose.EMAIL_VERIFY,
            "phone": PHONE,
            "user_id": 1,
            "email": EMAIL,
            "ttl": settings.EMAIL_OTP_TTL_MINUTES,
        }
    ]


@pytest.mark.parametrize(("smtp_password", "shown"), [("x", None), ("", "482913")])
async def test_test_mode_shows_the_verify_code_only_without_smtp(
    profile, issued, monkeypatch, smtp_password, shown
):
    profile.email_verified = False
    monkeypatch.setattr(settings, "OTP_TEST_MODE", True)
    monkeypatch.setattr(settings, "SMTP_PASSWORD", smtp_password)
    sent = await account_email.request_code(StubSession(), account(), PASSWORD, EMAIL, None)
    assert sent.test_otp == shown
    assert issued[0]["email"] == EMAIL


async def test_request_is_refused_without_issuing_a_code(profile, issued, monkeypatch):
    profile.email_verified = False
    assert await refused(account(), "SaiMatKhau1") == "E-AUTH-28"
    assert await refused(account(hashed_password=None, google_sub="g")) == "E-AUTH-35"
    profile.email = None
    assert await refused(account()) == "E-AUTH-36"
    profile.email, profile.email_verified = EMAIL, True
    assert await refused(account()) == "E-AUTH-37"
    profile.member = False
    assert await refused(account()) == "E-HV-8"
    profile.member, profile.email_verified = True, False
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "")
    assert await refused(account()) == "E-AUTH-38"
    assert issued == []


async def test_address_on_screen_must_be_the_saved_one(profile, issued):
    """Tab cũ còn hiện email trước khi đổi: không gửi mã tới địa chỉ người dùng không thấy."""
    profile.email_verified = False
    profile.email = "nguoi.khac@gmail.com"
    assert await refused(account()) == "E-AUTH-39"
    profile.email = EMAIL.lower()
    assert await refused(account()) == "E-AUTH-39"
    assert issued == []


async def test_daily_limit_stops_verification_mail(profile, issued, monkeypatch):
    profile.email_verified = False

    async def no_quota(_session) -> bool:
        return False

    monkeypatch.setattr(otp, "email_quota_left", no_quota)
    assert await refused(account()) == "E-AUTH-38"
    assert issued == []


async def test_right_code_after_email_changed_is_refused(profile, monkeypatch):
    async def verify(_session, purpose, phone, _code, token_minutes, *, user_id=None):
        assert (purpose, phone, user_id) == (OtpPurpose.EMAIL_VERIFY, PHONE, 1)
        return SimpleNamespace(email="cu@gmail.com"), None

    async def mark(_session, _customer_id, email, _actor) -> bool:
        assert email == "cu@gmail.com"
        return False

    monkeypatch.setattr(otp, "verify", verify)
    monkeypatch.setattr(members, "mark_email_verified", mark)
    session = StubSession()
    with pytest.raises(AppError) as caught:
        await account_email.verify(session, account(), "482913")
    assert caught.value.code == "E-AUTH-15"
    assert session.commits == 1  # mã đã dùng, không thử lại được


# ------------------------------------------------------------------ quên mật khẩu: chọn đường gửi


ZALO = ("ZALO_APP_ID", "ZALO_SECRET_KEY", "ZALO_REFRESH_TOKEN", "ZALO_TEMPLATE_OTP")


@pytest.fixture
def reset(monkeypatch, issued, profile):
    """Gọi ``request_reset`` cho một tài khoản; trả (kết quả, lần phát mã, mã có được gửi?)."""
    delivered: list = []

    async def deliver(code, _phone, *, show_in_log=False):
        delivered.append(code)

    monkeypatch.setattr(otp, "deliver", deliver)
    monkeypatch.setattr(recovery, "audit", lambda *_args: None)

    async def call(user: User | None, channel: str | None = None):
        issued.clear()
        delivered.clear()
        result = await recovery.request_reset(StubSession(user), PHONE, None, channel)
        [code] = issued
        return result, code, bool(delivered)

    return call


async def test_code_is_mailed_to_a_verified_email(reset):
    result, code, delivered = await reset(account())
    assert (code["user_id"], code["email"], delivered) == (1, EMAIL, True)
    assert code["purpose"] == OtpPurpose.PASSWORD_RESET
    assert result == recovery.ResetRequested(60, None)


async def test_unreachable_accounts_get_the_same_answer_and_a_decoy(reset, profile):
    """E-2: dòng mồi (``user_id`` None) – mã đúng cũng không dùng được, trả lời y hệt."""
    reached, mailed, _ = await reset(account())
    profile.email_verified = False
    answers = [await reset(user) for user in (None, account(), account(role=Role.ADMIN))]
    profile.email = None
    answers.append(await reset(account()))
    for result, code, delivered in answers:
        assert result == reached
        assert (code["user_id"], code["email"], delivered) == (None, None, False)
        # Cùng hạn: mồi chết sớm hơn mã thật thì chờ vài phút là phân biệt được
        assert code["ttl"] == mailed["ttl"] == settings.EMAIL_OTP_TTL_MINUTES


async def test_daily_limit_keeps_the_answer(reset, monkeypatch):
    reached, _, _ = await reset(account())

    async def no_quota(_session) -> bool:
        return False

    monkeypatch.setattr(otp, "email_quota_left", no_quota)
    result, code, delivered = await reset(account())
    assert result == reached
    assert (code["user_id"], code["email"], delivered) == (None, None, False)


async def test_accounts_without_email_still_use_the_phone_channel(reset, profile, monkeypatch):
    profile.email_verified = False
    for name in ZALO:
        monkeypatch.setattr(settings, name, "x")
    for user in (account(), account(role=Role.STAFF)):
        _, code, delivered = await reset(user)
        assert (code["user_id"], code["email"], delivered) == (1, None, True)


async def test_phone_only_setup_is_unchanged(reset, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "")
    for name in ZALO:
        monkeypatch.setattr(settings, name, "x")
    _, code, delivered = await reset(account())
    assert (code["user_id"], code["email"], delivered) == (1, None, True)
    assert code["ttl"] == settings.OTP_TTL_MINUTES


@pytest.mark.parametrize("channel", [None, "email"])
async def test_test_mode_hides_a_code_that_was_really_mailed(reset, monkeypatch, channel):
    """Link dev đã gửi được thư thật: mã chỉ nằm trong hộp thư, không hiện trên màn hình."""
    monkeypatch.setattr(settings, "OTP_TEST_MODE", True)
    result, code, delivered = await reset(account(), channel)
    assert result.test_otp is None
    assert (code["email"], delivered) == (EMAIL, True)


async def test_test_mode_still_shows_a_code_sent_to_the_phone(reset, profile, monkeypatch):
    monkeypatch.setattr(settings, "OTP_TEST_MODE", True)
    result, code, _ = await reset(account(), "phone")
    assert (result.test_otp, code["email"]) == ("482913", None)
    profile.email_verified = False  # đường tự chọn: không có email nhận mã thì mã tới SĐT
    result, code, _ = await reset(account())
    assert (result.test_otp, code["email"]) == ("482913", None)


async def test_test_mode_email_channel_answers_the_same_for_every_number(
    reset, profile, monkeypatch
):
    monkeypatch.setattr(settings, "OTP_TEST_MODE", True)
    reached, _, delivered = await reset(account(), "email")
    assert delivered and reached.test_otp is None
    profile.email_verified = False
    for user in (None, account(), account(role=Role.ADMIN), account(role=Role.STAFF)):
        result, _, delivered = await reset(user, "email")
        assert (result, delivered) == (reached, False)


async def test_test_mode_shows_other_phone_codes_when_mail_is_on(issued, monkeypatch):
    """Đăng ký, gắn SĐT, đặt online: mã luôn tới SĐT nên không phụ thuộc cấu hình email."""
    monkeypatch.setattr(settings, "OTP_TEST_MODE", True)
    google_user = account(phone=None)
    sent = [
        await registration.request(StubSession(), "Lan", PHONE, PASSWORD, None),
        await phone_link.request_code(StubSession(), google_user, PHONE, None),
        await auth_api.send_booking_phone_code(StubSession(), PHONE, None),
    ]
    assert [code.test_otp for code in sent] == ["482913"] * 3
    assert [code["email"] for code in issued] == [None] * 3


async def test_no_channel_at_all(reset, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "")
    with pytest.raises(AppError) as caught:
        await recovery.request_reset(StubSession(account()), PHONE, None)
    assert caught.value.code == "E-AUTH-23"


# ------------------------------------------------------------------ khách tự chọn kênh (K-2 … K-5)


def turn_on_zalo(monkeypatch) -> None:
    for name in ZALO:
        monkeypatch.setattr(settings, name, "x")


async def test_chosen_channel_is_the_only_one_used(reset, monkeypatch):
    """K-4: tài khoản có email mà chọn SĐT thì mã tới SĐT, và ngược lại."""
    turn_on_zalo(monkeypatch)
    _, code, delivered = await reset(account(), "phone")
    assert (code["user_id"], code["email"], delivered) == (1, None, True)
    _, code, delivered = await reset(account(), "email")
    assert (code["user_id"], code["email"], delivered) == (1, EMAIL, True)


async def test_email_channel_never_falls_back_to_the_phone(reset, profile, monkeypatch):
    turn_on_zalo(monkeypatch)
    reached, mailed, _ = await reset(account(), "email")
    profile.email_verified = False
    for user in (None, account(), account(role=Role.ADMIN), account(role=Role.STAFF)):
        result, code, delivered = await reset(user, "email")
        assert result == reached
        assert (code["user_id"], code["email"], delivered) == (None, None, False)
        assert code["ttl"] == mailed["ttl"]


async def test_email_channel_out_of_quota_does_not_switch(reset, monkeypatch):
    turn_on_zalo(monkeypatch)

    async def no_quota(_session) -> bool:
        return False

    monkeypatch.setattr(otp, "email_quota_left", no_quota)
    _, code, delivered = await reset(account(), "email")
    assert (code["user_id"], code["email"], delivered) == (None, None, False)


async def test_phone_channel_answers_the_same_for_every_number(reset, monkeypatch):
    turn_on_zalo(monkeypatch)
    answers = [await reset(user, "phone") for user in (account(), account(role=Role.STAFF), None)]
    assert [code["user_id"] for _, code, _ in answers] == [1, 1, None]
    assert [delivered for *_, delivered in answers] == [True, True, False]
    assert len({(result, code["ttl"]) for result, code, _ in answers}) == 1


@pytest.mark.parametrize("channel", ["email", "phone"])
async def test_channel_that_cannot_send_is_refused_for_every_number(reset, monkeypatch, channel):
    if channel == "email":
        monkeypatch.setattr(settings, "SMTP_PASSWORD", "")
        turn_on_zalo(monkeypatch)  # kênh kia chạy cũng không tự chuyển sang
    for user in (account(), None):
        with pytest.raises(AppError) as caught:
            await recovery.request_reset(StubSession(user), PHONE, None, channel)
        assert (caught.value.status_code, caught.value.code) == (503, "E-AUTH-23")


async def test_test_mode_without_smtp_shows_the_email_code(reset, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "")
    monkeypatch.setattr(settings, "OTP_TEST_MODE", True)
    result, code, _ = await reset(account(), "email")
    assert (result.test_otp, code["email"]) == ("482913", EMAIL)
    assert code["ttl"] == settings.EMAIL_OTP_TTL_MINUTES
    result, code, _ = await reset(account(), "phone")
    assert (result.test_otp, code["email"]) == ("482913", None)


async def test_channels_the_web_can_use(monkeypatch):
    async def channels(smtp: str, zalo: str, test_mode: bool) -> tuple[bool, bool]:
        monkeypatch.setattr(settings, "SMTP_USER", smtp)
        monkeypatch.setattr(settings, "SMTP_PASSWORD", smtp)
        for name in ZALO:
            monkeypatch.setattr(settings, name, zalo)
        monkeypatch.setattr(settings, "OTP_TEST_MODE", test_mode)
        out = await auth_router.password_reset_channels()
        return out.email, out.phone

    assert await channels("", "", False) == (False, False)
    assert await channels("x", "", False) == (True, False)
    assert await channels("", "x", False) == (False, True)
    assert await channels("", "", True) == (True, True)


# ------------------------------------------------------------------ đặt lại xong (E-6)


@pytest.fixture
def confirm(monkeypatch, profile):
    """``confirm_reset`` với dòng mã cho sẵn; trả số lần gọi R1 (nâng thành hội viên)."""
    enrolled: list = []

    async def enroll_account(_session, user):
        enrolled.append(user)

    async def replace_password(_session, user, hashed):
        user.hashed_password = hashed
        user.token_version += 1
        return 0

    monkeypatch.setattr(recovery.enroll, "enroll", enroll_account)
    monkeypatch.setattr(recovery.sessions, "replace_password", replace_password)
    monkeypatch.setattr(recovery, "audit", lambda *_args: None)

    async def call(user: User, email: str | None) -> int:
        async def redeem(*_args, **_kwargs):
            return SimpleNamespace(user_id=1, phone=PHONE, email=email)

        monkeypatch.setattr(otp, "redeem", redeem)
        await recovery.confirm_reset(StubSession(user), "token", NEW_PASSWORD)
        return len(enrolled)

    return call


async def test_email_reset_does_not_prove_the_phone(confirm):
    user = account(phone_verified_at=None, must_change_password=True)
    assert await confirm(user, EMAIL) == 0
    assert user.phone_verified_at is None
    assert user.must_change_password is False  # không bắt đổi mật khẩu ban đầu nữa
    assert user.token_version == 1  # phiên cũ hết hiệu lực


async def test_phone_reset_still_proves_the_phone(confirm):
    user = account(phone_verified_at=None)
    assert await confirm(user, None) == 1
    assert user.phone_verified_at is not None


async def test_reset_dies_when_the_recovery_email_changed(confirm, profile):
    """Khách gỡ email bị lộ khỏi hồ sơ thì mã đã gửi tới đó không đặt lại mật khẩu được nữa."""
    user = account()
    profile.email = "moi@gmail.com"
    with pytest.raises(AppError) as caught:
        await confirm(user, EMAIL)
    assert caught.value.code == "E-AUTH-16"
    assert user.token_version == 0


# ------------------------------------------------------------------ cờ cho giao diện


async def test_account_says_whether_codes_can_reach_a_phone(monkeypatch):
    """Có email không mở kênh SĐT (E-7): giao diện không mời xác minh SĐT."""
    monkeypatch.setattr(settings, "SMTP_USER", "san@gmail.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "x")
    monkeypatch.setattr(settings, "OTP_TEST_MODE", False)
    assert user_out(account()).phone_otp_ready is False
    monkeypatch.setattr(settings, "OTP_TEST_MODE", True)
    assert user_out(account()).phone_otp_ready is True


@pytest.mark.parametrize("hashed", ["x", None])
async def test_recovery_state_says_whether_there_is_a_password(profile, hashed):
    profile.email_verified = False
    user = account(hashed_password=hashed, google_sub="g", google_email=GOOGLE_EMAIL)
    session = StubSession()
    session.get = lambda _model, _id: _async(user)
    state = await auth_api.recovery_state(session, 1)
    assert (state.email_ready, state.has_password) == (True, hashed is not None)


async def _async(value):
    return value


# ------------------------------------------------------------------ đổi mật khẩu: giới hạn (E-12)


@pytest.fixture
def change(monkeypatch, counters):
    """Gọi route đổi mật khẩu; đếm số lần tới được bước so mật khẩu hiện tại."""
    reached: list[int] = []

    async def change_password(_session, user_id, _current, _new):
        reached.append(user_id)
        raise account_router.member_accounts.wrong_current_password()

    monkeypatch.setattr(account_router.member_accounts, "change_password", change_password)

    async def call(user: User) -> str:
        data = PasswordChangeIn(new_password="MatKhauMoi9", current_password="SaiMatKhau1")
        with pytest.raises(AppError) as caught:
            await account_router.change_password(data, user, None, StubSession())
        return caught.value.code

    call.reached = reached
    return call


async def test_guessing_the_current_password_is_limited_per_account(change):
    assert [await change(account()) for _ in range(6)] == ["E-AUTH-28"] * 5 + ["E-SEC-5"]
    assert await change(account(id=2)) == "E-AUTH-28"  # tài khoản khác không bị vạ lây
    assert change.reached == [1] * 5 + [2]


async def test_both_password_prompts_share_one_counter(change, profile, issued):
    """Hai đường hỏi mật khẩu hiện tại: cộng lại vẫn chỉ 5 lần."""
    profile.email_verified = False
    for _ in range(3):
        assert await refused(account(), "SaiMatKhau1") == "E-AUTH-28"
    assert [await change(account()) for _ in range(3)] == ["E-AUTH-28"] * 2 + ["E-SEC-5"]
    assert await refused(account()) == "E-SEC-5"


async def test_first_password_change_is_not_limited(change):
    """Đổi lần đầu không hỏi mật khẩu cũ nên không có gì để dò."""
    first = account(must_change_password=True)
    assert [await change(first) for _ in range(8)] == ["E-AUTH-28"] * 8


# ------------------------------------------------------------------ sân đặt lại mật khẩu (E-13)


@pytest.fixture
def admin_reset(monkeypatch):
    """``manage.set_password``; ghi lại thứ tự khóa và nhật ký."""
    order: list[str] = []
    changes: list = []

    async def call(c: Customer) -> tuple[list[str], list[str]]:
        async def by_ref(_session, _code):
            return c

        async def lock_phone(_session, phone):
            assert phone == PHONE
            order.append("SĐT")

        async def set_member_password(*_args):
            order.append("tài khoản")
            return SimpleNamespace(created=False, signed_out=True, active=True)

        class Session(StubSession):
            async def refresh(self, row, *, with_for_update=False):
                assert row is c and with_for_update
                order.append("hồ sơ")

        monkeypatch.setattr(manage, "by_ref", by_ref)
        monkeypatch.setattr(manage.auth, "lock_phone", lock_phone)
        monkeypatch.setattr(manage.auth, "set_member_password", set_member_password)
        monkeypatch.setattr(manage, "audit", lambda *args: changes.extend(args[-1]["changes"]))
        await manage.set_password(Session(), ACTOR, "HV0005", "MatKhauSan1")
        return order, changes

    return call


async def test_admin_reset_drops_the_email_verification(admin_reset):
    c = customer()
    order, changes = await admin_reset(c)
    assert (c.email, c.email_verified_at) == (EMAIL, None)
    assert [x["field"] for x in changes] == ["Mật khẩu", "Xác minh email"]
    assert EMAIL not in str(changes)
    # Cùng thứ tự với xác minh SĐT / đăng ký (SĐT trước) và sửa hồ sơ (hồ sơ trước tài khoản)
    assert order == ["SĐT", "hồ sơ", "tài khoản"]


async def test_admin_reset_logs_only_a_real_removal(admin_reset):
    _, changes = await admin_reset(customer(email_verified_at=None))
    assert [x["field"] for x in changes] == ["Mật khẩu"]


# ------------------------------------------------------------------ trần theo ngày, mỗi SĐT (E-14)


class LimitSession(StubSession):
    """Trả lần lượt (số mã, cũ nhất, mới nhất) của giờ qua rồi (số mã, cũ nhất) của ngày qua."""

    def __init__(self, day_count: int) -> None:
        super().__init__()
        self.queries = 0
        self.statements: list = []
        self.day_count = day_count

    async def execute(self, _statement):
        self.queries += 1
        self.statements.append(_statement)
        oldest = datetime.now(UTC) - timedelta(hours=20)
        row = (0, None, None) if self.queries == 1 else (self.day_count, oldest)
        return SimpleNamespace(one=lambda: row)


async def limit_of(purpose: OtpPurpose, day_count: int) -> int | None:
    try:
        await otp._check_limits(LimitSession(day_count), PHONE, None, datetime.now(UTC), purpose)
    except AppError as e:
        assert (e.status_code, e.code) == (429, "E-AUTH-13")
        return e.detail["retry_after"]
    return None


@pytest.mark.parametrize("purpose", [OtpPurpose.PASSWORD_RESET, OtpPurpose.EMAIL_VERIFY])
async def test_ten_codes_a_day_per_phone(issued, purpose):
    assert settings.OTP_MAX_PER_DAY == 10
    assert await limit_of(purpose, 9) is None
    assert abs(await limit_of(purpose, 10) - 4 * 3600) <= 5  # mã cũ nhất đủ 24 giờ


async def test_daily_limit_does_not_touch_other_codes_or_phone_only_setups(issued, monkeypatch):
    for purpose in (OtpPurpose.REGISTER, OtpPurpose.BOOKING_PHONE, OtpPurpose.PHONE_VERIFY):
        assert await limit_of(purpose, 99) is None
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "")
    assert await limit_of(OtpPurpose.PASSWORD_RESET, 99) is None


@pytest.mark.parametrize("purpose", list(OtpPurpose))
async def test_only_email_verification_counts_email_verification_codes(issued, purpose):
    """Đếm chung thì người lạ thấy số vừa xác minh email hết lượt sớm hơn số khác."""
    session = LimitSession(0)
    await otp._check_limits(session, PHONE, None, datetime.now(UTC), purpose)
    assert session.queries == (2 if purpose in otp.MAILED_PURPOSES else 1)
    for statement in session.statements:
        sql = str(statement.compile(dialect=postgresql.dialect()))
        assert ("purpose !=" in sql) is (purpose != OtpPurpose.EMAIL_VERIFY)


# ------------------------------------------------------------------ xác minh lúc sân đặt mật khẩu


async def test_verification_loses_to_an_admin_reset_that_just_finished(profile, monkeypatch):
    """Yêu cầu qua kiểm phiên trước khi sân đặt mật khẩu xong: không ghi lại dấu xác minh."""
    order: list[str] = []

    async def lock_phone(_session, phone):
        assert phone == PHONE
        order.append("SĐT")

    async def never(*_args, **_kwargs):
        raise AssertionError("không được tới bước này")

    class Session(StubSession):
        async def refresh(self, row, **_options):
            order.append("đọc lại")
            row.token_version += 1  # sân vừa đặt mật khẩu

    monkeypatch.setattr(otp, "lock_phone", lock_phone)
    monkeypatch.setattr(otp, "verify", never)
    monkeypatch.setattr(members, "mark_email_verified", never)
    with pytest.raises(AppError) as caught:
        await account_email.verify(Session(), account(), "482913")
    assert (caught.value.status_code, caught.value.code) == (401, "E-AUTH-1")
    assert order == ["SĐT", "đọc lại"]


# ------------------------------------------------------------------ cờ kênh email (E-16)


def test_email_code_channel(monkeypatch):
    monkeypatch.setattr(settings, "OTP_TEST_MODE", False)
    monkeypatch.setattr(settings, "SMTP_USER", "san@gmail.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "")
    assert settings.email_code_ready is False
    monkeypatch.setattr(settings, "OTP_TEST_MODE", True)
    assert settings.email_code_ready is True  # link dev thử được khi chưa dán SMTP
    monkeypatch.setattr(settings, "OTP_TEST_MODE", False)
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "x")
    assert settings.email_code_ready is True
