"""Email của tài khoản khách: địa chỉ nhận mã quên mật khẩu + xác minh email hồ sơ.

- Chỉ email **đã xác minh** mới nhận mã: email hồ sơ hội viên trước, rồi email của Google đang
  liên kết (Google đã xác minh). Admin / nhân viên không có đường này.
- Xác minh email phải nhập lại mật khẩu: máy để quên đăng nhập thì người khác không gắn được email
  của họ rồi chiếm tài khoản. Tài khoản chỉ dùng Google không có mật khẩu -> dùng luôn email Google.
- Mã gắn với tài khoản **và** địa chỉ lúc gửi: email hồ sơ đổi giữa chừng thì mã hết tác dụng.
Email hồ sơ thuộc module Hội viên – chỉ đọc / ghi qua ``members.api``.
"""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AppError
from app.core.security import in_hashing_thread, verify_password
from app.modules.auth import enroll, login, membership, otp
from app.modules.auth.deps import unauthenticated
from app.modules.auth.member_accounts import wrong_current_password
from app.modules.auth.models import OtpPurpose, Role, User


@dataclass(frozen=True)
class CodeSent:
    resend_after: int
    test_otp: str | None


def no_password() -> AppError:
    return AppError(
        "E-AUTH-35",
        "Tài khoản đăng nhập bằng Google dùng luôn email Google để lấy lại mật khẩu, "
        "không cần xác minh.",
        409,
    )


def no_email() -> AppError:
    return AppError("E-AUTH-36", "Vui lòng thêm email vào hồ sơ trước khi xác minh.", 409)


def already_verified() -> AppError:
    return AppError("E-AUTH-37", "Email này đã được xác minh.", 409)


def email_changed() -> AppError:
    return AppError(
        "E-AUTH-39",
        "Email trong hồ sơ vừa được đổi ở nơi khác. Vui lòng xem lại email rồi xác minh lại.",
        409,
    )


def unavailable() -> AppError:
    """Chưa cấu hình gửi thư, hoặc đã chạm trần số thư trong ngày."""
    return AppError(
        "E-AUTH-38", "Chưa gửi được mã qua email. Vui lòng thử lại sau hoặc liên hệ sân.", 503
    )


async def recovery_email(session: AsyncSession, user: User) -> str | None:
    """Địa chỉ nhận mã quên mật khẩu của tài khoản, hoặc None."""
    if user.role != Role.MEMBER:
        return None
    # Import trong hàm: members -> booking_engine -> core.permissions -> auth (tránh vòng import)
    from app.modules.members import api as members

    customer_id = await membership.member_profile_id(session, user)
    if customer_id is not None:
        profile = await members.get_self_profile(session, customer_id)
        if profile is not None and profile.email_verified:
            return profile.email
    return user.google_email if user.google_sub is not None else None


async def request_code(
    session: AsyncSession, user: User, current_password: str, shown_email: str, ip: str | None
) -> CodeSent:
    """Gửi mã tới email hồ sơ (commit). ``shown_email``: địa chỉ người dùng đang nhìn thấy – khác
    địa chỉ đang lưu thì không gửi, để mã không tới nơi họ không biết."""
    from app.modules.members import api as members

    if not settings.email_code_ready:
        raise unavailable()
    customer_id = await membership.member_profile_id(session, user)
    if customer_id is None or user.phone is None:
        raise members.not_member()
    if user.hashed_password is None:
        raise no_password()
    profile = await members.get_self_profile(session, customer_id)
    if profile is None or profile.email is None:
        raise no_email()
    if profile.email != shown_email:
        raise email_changed()
    if profile.email_verified:
        raise already_verified()
    await login.limit_password_checks(user.id)
    if not await in_hashing_thread(verify_password, current_password, user.hashed_password):
        raise wrong_current_password()
    if not await otp.email_quota_left(session):
        raise unavailable()
    issued = await otp.issue(
        session,
        OtpPurpose.EMAIL_VERIFY,
        user.phone,
        user.id,
        ip,
        email=profile.email,
        ttl_minutes=settings.EMAIL_OTP_TTL_MINUTES,
    )
    phone = user.phone
    await session.commit()
    await otp.deliver(issued, phone)
    return CodeSent(issued.resend_after, issued.otp if settings.OTP_TEST_MODE else None)


async def verify(session: AsyncSession, user: User, code: str) -> None:
    """Mã đúng -> email hồ sơ đã xác minh (commit). Email đã đổi -> ``E-AUTH-15``, mã bỏ đi.

    Khóa SĐT rồi đọc lại tài khoản: sân vừa đặt lại mật khẩu (cùng khóa này) thì phiên đang gọi đã
    hết hiệu lực, không được ghi lại dấu xác minh vừa bị gỡ."""
    from app.modules.members import api as members

    customer_id = await membership.member_profile_id(session, user)
    if customer_id is None or user.phone is None:
        raise members.not_member()
    version = user.token_version
    await otp.lock_phone(session, user.phone)
    await session.refresh(user)
    if user.token_version != version or not user.is_active:
        await session.rollback()
        raise unauthenticated("expired")
    actor = enroll.actor_of(user)
    row, _ = await otp.verify(
        session, OtpPurpose.EMAIL_VERIFY, user.phone, code, None, user_id=user.id
    )
    marked = await members.mark_email_verified(session, customer_id, row.email, actor)
    await session.commit()
    if not marked:
        raise otp.code_dead()
