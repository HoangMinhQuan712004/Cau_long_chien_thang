"""Quên mật khẩu bằng OTP (T-013 AC14–AC18, AC29, AC30) – mọi vai.

Đường gửi do khách chọn (``channel``), chỉ gửi đúng đường đó, không tự chuyển:
- ``email``: tới email nhận mã của tài khoản (``account_email.recovery_email``); Admin / nhân viên
  không có đường này.
- ``phone``: tới SĐT qua Zalo / chế độ thử, kể cả khi tài khoản có email.
- không gửi ``channel`` (trang bản cũ còn mở lúc lên bản): email nếu có, không thì SĐT.
Đường không gửi được cho cả web -> 503 ``E-AUTH-23``, giống nhau cho mọi số.

Chống dò tài khoản: SĐT không có tài khoản, hoặc không nhận được mã qua đường đã chọn, vẫn nhận
202 y hệt và có dòng mã "mồi" (``user_id`` NULL) cùng hạn, đếm lượt nhập sai như mã thật.

Mã qua email chỉ chứng minh giữ hộp thư: đặt lại mật khẩu xong **không** ghi đã xác minh SĐT, không
nâng thành hội viên.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditActor, audit
from app.core.config import settings
from app.core.errors import AppError
from app.core.security import hash_password, in_hashing_thread
from app.modules.auth import account_email, enroll, otp, sessions
from app.modules.auth.member_accounts import reuses_password, same_as_old, same_as_phone
from app.modules.auth.models import OtpPurpose, User
from app.modules.auth.schemas import ResetChannel

SYSTEM = AuditActor(type="system", id=None, label="Hệ thống")


@dataclass(frozen=True)
class ResetRequested:
    resend_after: int
    test_otp: str | None


def unavailable() -> AppError:
    return AppError(
        "E-AUTH-23",
        "Chức năng quên mật khẩu đang tạm ngưng. Vui lòng liên hệ chủ sân.",
        503,
    )


async def _mail_to(session: AsyncSession, user: User) -> str | None:
    """Địa chỉ sẽ gửi mã; None: tài khoản không có email nhận mã, hoặc đã chạm trần thư trong
    ngày."""
    email = await account_email.recovery_email(session, user)
    return email if email and await otp.email_quota_left(session) else None


async def request_reset(
    session: AsyncSession, phone: str, ip: str | None, channel: ResetChannel | None = None
) -> ResetRequested:
    if channel == "email":  # chế độ thử cũng tính là có kênh: mã hiện trên màn hình
        by_email, by_phone = settings.email_code_ready, False
    elif channel == "phone":
        by_email, by_phone = False, settings.otp_channel_ready
    else:
        by_email, by_phone = settings.email_configured, settings.otp_channel_ready
    if not (by_email or by_phone):
        raise unavailable()
    user = await session.scalar(select(User).where(User.phone == phone, User.is_active))
    email = await _mail_to(session, user) if user is not None and by_email else None
    reachable = user is not None and (email is not None or by_phone)
    # Một hạn cho mọi mã khi có kênh email: mã mồi / mã qua SĐT chết sớm hơn mã qua email thì chờ
    # vài phút rồi nhập thử là biết SĐT nào có email đã xác minh
    long_lived = channel == "email" or settings.email_configured
    ttl = settings.EMAIL_OTP_TTL_MINUTES if long_lived else settings.OTP_TTL_MINUTES
    issued = await otp.issue(
        session,
        OtpPurpose.PASSWORD_RESET,
        phone,
        user.id if reachable else None,
        ip,
        email=email,
        ttl_minutes=ttl,
    )
    if user is not None:
        audit(session, SYSTEM, "auth.password_reset_requested", "user", str(user.id))
    await session.commit()
    if user is None or not reachable:
        return ResetRequested(issued.resend_after, None)
    is_staff = user.role in sessions.ADMIN_ROLES
    await otp.deliver(issued, phone, show_in_log=is_staff)
    # Chế độ thử (chỉ link dev; production cấm bật): trả mã của mọi tài khoản, kể cả Admin / NV
    # (người dùng chốt 02/12 – chưa có Zalo; trước đó AC29 chỉ ghi mã Admin / NV ra log server)
    test_otp = issued.otp if settings.OTP_TEST_MODE else None
    return ResetRequested(issued.resend_after, test_otp)


async def verify_reset(session: AsyncSession, phone: str, code: str) -> str:
    """Mã đúng -> ``reset_token`` (hạn ``OTP_RESET_TOKEN_MINUTES``, dùng một lần)."""
    _, token = await otp.verify(
        session, OtpPurpose.PASSWORD_RESET, phone, code, settings.OTP_RESET_TOKEN_MINUTES
    )
    await session.commit()
    return token


def token_invalid() -> AppError:
    return AppError("E-AUTH-16", "Phiên đặt lại mật khẩu đã hết hạn. Vui lòng làm lại từ đầu.", 400)


async def confirm_reset(session: AsyncSession, reset_token: str, new_password: str) -> None:
    """Đổi mật khẩu, ``token_version += 1``, thu hồi mọi phiên quản trị, gỡ khóa.

    Mật khẩu mới trùng SĐT / trùng mật khẩu cũ -> rollback: token còn dùng được để nhập lại.
    """
    hashed = await in_hashing_thread(hash_password, new_password)  # băm trước khi khóa
    row = await otp.redeem(session, OtpPurpose.PASSWORD_RESET, reset_token, consume=True)
    if row is None or row.user_id is None:
        await session.rollback()
        raise token_invalid()
    # Khóa SĐT trước tài khoản như sân đặt mật khẩu / xác minh SĐT: R1 bên dưới khóa thêm hồ sơ
    await otp.lock_phone(session, row.phone)
    user = await session.scalar(
        select(User).where(User.id == row.user_id, User.is_active).with_for_update()
    )
    if user is None:
        await session.rollback()
        raise token_invalid()
    if row.email is not None and row.email != await account_email.recovery_email(session, user):
        await session.rollback()  # email nhận mã đã bị đổi / gỡ sau khi gửi
        raise token_invalid()
    if new_password == user.phone:
        await session.rollback()
        raise same_as_phone()  # "mật khẩu = SĐT" chỉ cho lúc sân tạo tài khoản hội viên
    if await reuses_password(user, new_password):
        await session.rollback()
        raise same_as_old()
    revoked = await sessions.replace_password(session, user, hashed)
    user.must_change_password = False  # vừa tự đặt mật khẩu mới -> không bắt đổi nữa (T-015)
    by_phone = row.email is None
    if by_phone and user.phone == row.phone and user.phone_verified_at is None:
        user.phone_verified_at = datetime.now(UTC)  # vừa nhận mã ở SĐT này
    audit(
        session,
        AuditActor(
            type=sessions.actor_type_of(user.role), id=user.id, label=sessions.actor_label(user)
        ),
        "auth.password_reset_done",
        "user",
        str(user.id),
        {"revoked_sessions": revoked},
    )
    if by_phone:
        await enroll.enroll(session, user)  # SĐT đã xác minh = hội viên (T-021 AC6)
    await session.commit()
    if not user.is_active:  # hồ sơ hội viên cùng SĐT đang Ngừng
        raise enroll.account_locked()
