"""Tự đặt mật khẩu mới trùng mật khẩu cũ -> E-AUTH-40, không đổi gì. Không cần DB (phiên giả).

Chạy riêng: ``pytest --noconftest tests/test_same_password.py``. Luồng API thật có DB ở
``test_same_password_api.py``.
"""

from functools import cache
from types import SimpleNamespace

import pytest

from app.core.errors import AppError
from app.core.security import hash_password, verify_password
from app.modules.auth import admin_account, member_accounts, otp, recovery
from app.modules.auth.models import Role, User
from tests.stub_session import StubSession

PHONE = "0987654321"
OLD = "MatKhauCu1"
NEW = "MatKhauMoi9"
WRONG = "SaiMatKhau1"


@cache
def hashed(password: str) -> str:
    return hash_password(password)


def account(**changes) -> User:
    values = {
        "id": 1,
        "phone": PHONE,
        "full_name": "Lan",
        "role": Role.MEMBER,
        "is_active": True,
        "hashed_password": hashed(OLD),
        "must_change_password": False,
        "token_version": 0,
        **changes,
    }
    return User(**values)


@pytest.fixture
def effects(monkeypatch):
    """Ghi lại việc chỉ được làm khi đổi thật: thay mật khẩu (kèm đăng xuất nơi khác), nhật ký."""
    done: list[str] = []

    async def replace_password(_session, user, new_hash, keep_session_id=None):
        user.hashed_password = new_hash
        done.append("replace")
        return 0

    async def enroll(*_args): ...

    async def redeem(*_args, **_kwargs):
        return SimpleNamespace(user_id=1, phone=PHONE, email=None)

    async def lock_phone(*_args): ...

    monkeypatch.setattr(member_accounts.sessions, "replace_password", replace_password)
    monkeypatch.setattr(recovery.enroll, "enroll", enroll)
    monkeypatch.setattr(otp, "redeem", redeem)
    monkeypatch.setattr(otp, "lock_phone", lock_phone)
    for module in (member_accounts, admin_account, recovery):
        monkeypatch.setattr(module, "audit", lambda *_args: done.append("audit"))
    return done


async def member_change(session, current, new):
    await member_accounts.change_password(session, 1, current, new)


async def admin_change(session, current, new):
    session.scalars_left.append(9)  # đọc dưới khóa: phiên đang gọi vẫn mở
    await admin_account.change_password(session, 1, 9, current, new)


async def reset(session, _current, new):
    await recovery.confirm_reset(session, "token", new)


EVERY_WAY = pytest.mark.parametrize("way", [member_change, admin_change, reset])
WITH_CURRENT = pytest.mark.parametrize("way", [member_change, admin_change])


async def refused(way, user: User, new: str, current: str | None = OLD) -> tuple[AppError, int]:
    """Lỗi trả về và số lần rollback; tài khoản không được đổi gì."""
    before = (user.hashed_password, user.token_version, user.must_change_password)
    session = StubSession(user)
    with pytest.raises(AppError) as caught:
        await way(session, current, new)
    assert (user.hashed_password, user.token_version, user.must_change_password) == before
    assert session.commits == 0
    return caught.value, session.rollbacks


@EVERY_WAY
async def test_reusing_the_old_password_changes_nothing(effects, way):
    error, _ = await refused(way, account(), OLD)
    assert (error.status_code, error.code) == (422, "E-AUTH-40")
    assert error.detail["message"] == "Mật khẩu mới phải khác mật khẩu cũ."
    assert effects == []


@EVERY_WAY
async def test_a_different_password_is_accepted(effects, way):
    user = account()
    session = StubSession(user)
    await way(session, OLD, NEW)
    assert verify_password(NEW, user.hashed_password)
    assert session.commits == 1 and effects == ["replace", "audit"]


@WITH_CURRENT
async def test_the_current_password_is_checked_first(effects, way):
    """P-3: chưa biết mật khẩu hiện tại thì không được cho biết mật khẩu mới có trùng hay không."""
    error, _ = await refused(way, account(), OLD, current=WRONG)
    assert (error.status_code, error.code) == (400, "E-AUTH-28")


async def test_first_change_cannot_keep_the_password_the_club_gave(effects):
    """Đổi lần đầu không hỏi mật khẩu hiện tại nhưng vẫn phải đặt mật khẩu khác."""
    error, _ = await refused(member_change, account(must_change_password=True), OLD, current=None)
    assert error.code == "E-AUTH-40"


@pytest.mark.parametrize("way", [member_change, reset])
async def test_same_as_phone_is_reported_first(effects, way):
    """P-6: mật khẩu ban đầu = SĐT, gõ lại SĐT thì cả hai cùng đúng."""
    user = account(hashed_password=hashed(PHONE))
    error, _ = await refused(way, user, PHONE, current=PHONE)
    assert error.code == "E-AUTH-26"


async def test_refused_reset_gives_the_token_back(effects):
    """P-4: rollback thì phiên đặt lại chưa bị tiêu, khách nhập mật khẩu khác là xong."""
    _, rollbacks = await refused(reset, account(), OLD)
    assert rollbacks == 1


async def test_reset_of_an_account_without_a_password_skips_the_check(effects):
    user = account(hashed_password=None)
    await reset(StubSession(user), None, NEW)
    assert verify_password(NEW, user.hashed_password)
