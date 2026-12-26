"""Đăng nhập / phiên (T-013 AC1–AC8, AC19). Ghi cần Origin; Idempotency-Key không bắt buộc."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditActor, audit
from app.core.config import settings
from app.core.context import client_ip
from app.core.middleware import require_origin
from app.core.params import path_id
from app.core.permissions import Perm, Principal, require
from app.core.security import decode_token
from app.modules.auth import (
    account_email,
    cookies,
    google,
    login,
    member_accounts,
    membership,
    phone,
    recovery,
    registration,
    service,
    sessions,
    staff,
)
from app.modules.auth.deps import (
    REFRESH_COOKIE,
    AuthStateDep,
    CurrentCustomer,
    CustomerAnyState,
    SessionDep,
    unauthenticated,
)
from app.modules.auth.models import AdminSession, SessionEndReason, User
from app.modules.auth.schemas import (
    AdminSignInOut,
    CustomerSignInOut,
    EmailCodeIn,
    EmailOtpIn,
    GoogleSignInIn,
    OtpSentOut,
    PhoneIn,
    PhoneOtpIn,
    PhoneVerifyOut,
    RegisterOut,
    RegisterRequestIn,
    RegisterVerifyIn,
    ResetChannelsOut,
    ResetConfirmIn,
    ResetRequestIn,
    ResetTokenOut,
    SignInIn,
    SignInOut,
    UserOut,
    user_out,
)

# Mọi lệnh ghi của auth: Origin bắt buộc kể cả chưa có cookie (T-013 SEC9)
router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(require_origin)])


async def account_out(session: AsyncSession, user: User) -> UserOut:
    """``UserOut`` + ``is_member`` (hồ sơ hội viên cùng SĐT – khu hội viên, T-016)."""
    out = user_out(user)
    out.is_member = await membership.member_profile_id(session, user) is not None
    return out


@router.post("/sign-in", response_model=SignInOut)
async def sign_in(data: SignInIn, request: Request, response: Response, session: SessionDep):
    """Một ô "SĐT hoặc tên đăng nhập" + mật khẩu.

    Khách -> JWT (cookie); Admin / NV -> phiên quản trị (cookie ``admin_session``, trượt 30 ngày).
    Lỗi: 401 E-AUTH-10 · 423 E-AUTH-11 (khóa 15 phút, ``retry_after``) · 429 E-AUTH-12 (theo IP).
    """
    user, admin = await login.sign_in(
        session, data.login, data.password, request.headers.get("user-agent"), client_ip()
    )
    if admin is None:
        cookies.set_auth_cookies(response, user)
        return CustomerSignInOut(account=await account_out(session, user))
    admin_session, token = admin
    cookies.set_admin_cookie(response, token)
    return AdminSignInOut(account=sessions.to_account(user), expires_at=admin_session.expires_at)


@router.post("/google", response_model=CustomerSignInOut)
async def google_sign_in(data: GoogleSignInIn, response: Response, session: SessionDep):
    """Đăng nhập khách bằng ID token Google; lần đầu tạo tài khoản (không mật khẩu, không SĐT).

    Lỗi: 401 E-AUTH-20 · 404 E-AUTH-19 (chưa bật) · 429 E-AUTH-12 (IP) · 503 E-AUTH-21.
    """
    user = await google.sign_in(session, data.credential, client_ip())
    cookies.set_auth_cookies(response, user)
    return CustomerSignInOut(account=await account_out(session, user))


@router.post("/register/request", response_model=OtpSentOut, status_code=status.HTTP_202_ACCEPTED)
async def register_request(data: RegisterRequestIn, session: SessionDep):
    """Đăng ký bước 1 (T-021): gửi OTP; **chưa** tạo tài khoản. Mọi SĐT nhận cùng một trả lời.

    Lỗi: 422 (quy tắc mật khẩu) / E-AUTH-26 (mật khẩu = SĐT) · 429 E-SEC-5 (> 10 lần / giờ / IP)
    / E-AUTH-13 (gửi mã quá nhiều) · 503 E-AUTH-23 (không có kênh gửi OTP).
    """
    sent = await registration.request(
        session, data.full_name, data.phone, data.password, client_ip()
    )
    return OtpSentOut(resend_after=sent.resend_after, test_otp=sent.test_otp)


@router.post("/register/verify", response_model=RegisterOut, status_code=status.HTTP_201_CREATED)
async def register_verify(data: RegisterVerifyIn, response: Response, session: SessionDep):
    """Đăng ký bước 2: mã đúng -> tạo tài khoản + hội viên (R1), đăng nhập luôn (cookie).

    Lỗi: 400 E-AUTH-14 (``attempts_left``) / E-AUTH-15 · 409 E-AUTH-22 (SĐT đã có tài khoản –
    chỉ báo sau khi nhập đúng mã, kèm ``phone``) · 403 E-AUTH-31 (hội viên đang Ngừng).
    """
    result = await registration.verify(session, data.phone, data.otp)
    cookies.set_auth_cookies(response, result.account)
    return RegisterOut(
        account=await account_out(session, result.account),
        member_code=result.member_code,
        upgraded_from_temp=result.upgraded_from_temp,
    )


@router.post(
    "/register",
    status_code=status.HTTP_410_GONE,
    deprecated=True,
    responses={410: {"description": "E-AUTH-32"}},
)
async def register_closed():
    """Đăng ký không OTP đã đóng (T-021 SEC1) – dùng ``/auth/register/request`` + ``/verify``."""
    raise registration.closed()


@router.post("/refresh", response_model=UserOut)
async def refresh(request: Request, response: Response, session: SessionDep):
    token = request.cookies.get(REFRESH_COOKIE)
    claims = decode_token(token, "refresh") if token else None
    user = (
        await service.get_customer(session, int(claims.subject), claims.version) if claims else None
    )
    if user is None:
        raise unauthenticated("expired")
    cookies.set_auth_cookies(response, user)
    return await account_out(session, user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response):
    cookies.delete_auth_cookies(response)


@router.get("/me", response_model=UserOut)
async def me(user: CustomerAnyState, session: SessionDep):
    """Không chặn khi còn phải đổi mật khẩu: trả ``must_change_password`` để FE chuyển trang."""
    return await account_out(session, user)


# ---------------------------------------------------------------- quên mật khẩu (OTP)


@router.get("/password-reset/channels", response_model=ResetChannelsOut)
async def password_reset_channels():
    """Web đang gửi được mã quên mật khẩu qua đâu (màn chọn cách nhận mã). Công khai, không nhận
    SĐT nên không cho biết gì về tài khoản nào."""
    return ResetChannelsOut(email=settings.email_code_ready, phone=settings.otp_channel_ready)


@router.post(
    "/password-reset/request", response_model=OtpSentOut, status_code=status.HTTP_202_ACCEPTED
)
async def password_reset_request(data: ResetRequestIn, session: SessionDep):
    """Gửi mã qua ``channel`` khách chọn: ``email`` (email đã xác minh của tài khoản) hoặc
    ``phone``; không gửi ``channel`` thì email trước, không có thì SĐT. SĐT không có tài khoản /
    không nhận được mã qua đường đó cũng trả y hệt. 429 E-AUTH-13 (chung hai đường) · 503 E-AUTH-23
    (đường đó đang không gửi được)."""
    result = await recovery.request_reset(session, data.phone, client_ip(), data.channel)
    return OtpSentOut(resend_after=result.resend_after, test_otp=result.test_otp)


@router.post("/password-reset/verify", response_model=ResetTokenOut)
async def password_reset_verify(data: PhoneOtpIn, session: SessionDep):
    """Mã đúng -> ``reset_token`` (10 phút). 400 E-AUTH-14 (``attempts_left``) / E-AUTH-15."""
    return ResetTokenOut(reset_token=await recovery.verify_reset(session, data.phone, data.otp))


@router.post("/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT)
async def password_reset_confirm(data: ResetConfirmIn, session: SessionDep):
    """Đặt mật khẩu mới; JWT / phiên cũ hết hiệu lực. 400 E-AUTH-16 · 422 E-AUTH-26 (trùng SĐT) /
    E-AUTH-40 (trùng mật khẩu cũ): ``reset_token`` còn dùng được để nhập lại."""
    await recovery.confirm_reset(session, data.reset_token, data.password)


# ---------------------------------------------------------------- xác minh SĐT (khách)


@router.post("/phone/request", response_model=OtpSentOut, status_code=status.HTTP_202_ACCEPTED)
async def phone_verify_request(data: PhoneIn, user: CurrentCustomer, session: SessionDep):
    """Gửi mã xác minh SĐT. 409 E-AUTH-17 · 429 E-AUTH-13 · 503 E-AUTH-24 (không có kênh gửi)."""
    sent = await phone.request_code(session, user, data.phone, client_ip())
    return OtpSentOut(resend_after=sent.resend_after, test_otp=sent.test_otp)


@router.post("/phone/verify", response_model=PhoneVerifyOut)
async def phone_verify(
    data: PhoneOtpIn, user: CurrentCustomer, response: Response, session: SessionDep
):
    """Mã đúng -> gắn SĐT; SĐT đã có chủ là khách -> gộp tài khoản Google vào đó (JWT mới).
    Xác minh xong là hội viên (T-021 R1): ``became_member``, ``member_code``.

    Lỗi: 400 E-AUTH-14 / E-AUTH-15 · 409 E-AUTH-17 / E-AUTH-18 · 403 E-AUTH-31 (hội viên Ngừng).
    """
    result = await phone.verify(session, user.id, data.phone, data.otp)
    cookies.set_auth_cookies(response, result.account)
    return PhoneVerifyOut(
        merged=result.merged,
        password_cleared=result.password_cleared,
        account=await account_out(session, result.account),
        became_member=result.became_member,
        member_code=result.member_code,
    )


# ---------------------------------------------------------------- xác minh email hồ sơ (hội viên)


@router.post("/email/request", response_model=OtpSentOut, status_code=status.HTTP_202_ACCEPTED)
async def email_verify_request(data: EmailCodeIn, user: CurrentCustomer, session: SessionDep):
    """Gửi mã tới email đang có trong hồ sơ; cần mật khẩu hiện tại (tối đa 5 lần / 10 phút, chung
    với ``/auth/password/change``).

    Lỗi: 400 E-AUTH-28 (mật khẩu sai) · 403 E-HV-8 · 409 E-AUTH-35 (chỉ dùng Google) / E-AUTH-36
    (hồ sơ chưa có email) / E-AUTH-37 (đã xác minh) / E-AUTH-39 (email đang lưu khác ``email``)
    · 429 E-SEC-5 / E-AUTH-13 · 503 E-AUTH-38.
    """
    sent = await account_email.request_code(
        session, user, data.current_password, data.email, client_ip()
    )
    return OtpSentOut(resend_after=sent.resend_after, test_otp=sent.test_otp)


@router.post("/email/verify", status_code=status.HTTP_204_NO_CONTENT)
async def email_verify(data: EmailOtpIn, user: CurrentCustomer, session: SessionDep):
    """Mã đúng -> email hồ sơ đã xác minh. 400 E-AUTH-14 (``attempts_left``) / E-AUTH-15 (hết hạn,
    hoặc email hồ sơ đã đổi sau khi gửi mã) · 401 E-AUTH-1 (sân vừa đặt lại mật khẩu) · 403 E-HV-8.
    """
    await account_email.verify(session, user, data.otp)


# ---------------------------------------------------------------- phiên quản trị

admin_router = APIRouter(prefix="/admin/auth", tags=["admin: auth"])


async def current_admin_any_state(state: AuthStateDep) -> tuple[AdminSession, User]:
    """Kể cả còn phải đổi mật khẩu – chỉ cho ``/admin/auth/me`` và đặt mật khẩu lần đầu."""
    if state.admin_session is None or state.user is None:
        raise unauthenticated(state.reason)
    return state.admin_session, state.user


AdminSessionAnyState = Annotated[tuple[AdminSession, User], Depends(current_admin_any_state)]


async def current_admin(current: AdminSessionAnyState) -> tuple[AdminSession, User]:
    """Admin / NV đã thay mật khẩu được giao; chưa -> 403 ``E-AUTH-25``."""
    if current[1].must_change_password:
        raise member_accounts.must_change()
    return current


AdminSessionDep = Annotated[tuple[AdminSession, User], Depends(current_admin)]


@admin_router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def admin_logout(response: Response, state: AuthStateDep, session: SessionDep):
    """Kết thúc phiên trên máy này (không ảnh hưởng phiên ở máy khác)."""
    cookies.delete_admin_cookie(response)
    if state.admin_session is None or state.user is None:
        return
    admin_session = await session.get(AdminSession, state.admin_session.id)
    if admin_session is None or admin_session.revoked_at is not None:
        return
    admin_session.revoked_at = datetime.now(UTC)
    admin_session.revoked_reason = SessionEndReason.LOGOUT
    user = state.user
    audit(
        session,
        AuditActor(
            type=sessions.actor_type_of(user.role), id=user.id, label=sessions.actor_label(user)
        ),
        "auth.logout",
        "user",
        str(user.id),
        sessions.account_detail(user, session_id=admin_session.id),
    )
    await session.commit()


# ---------------------------------------------------------------- nhân viên (chỉ Admin)

staff_router = APIRouter(prefix="/admin/staff", tags=["admin: staff"])

StaffManager = Annotated[Principal, Depends(require(Perm.STAFF_MANAGE))]
# Id ngoài khoảng cột -> 404 như không tồn tại (T-070)
StaffId = path_id("staff_id", staff.not_found)
StaffSessionId = path_id("session_id", staff.session_not_found)


def _actor(p: Principal) -> AuditActor:
    return AuditActor(type=p.actor_type, id=p.actor_id, label=p.label)


@staff_router.get("", response_model=list[staff.StaffOut])
async def list_staff(_: StaffManager, session: SessionDep):
    """Mã, họ tên, tên đăng nhập, trạng thái, lần đăng nhập gần nhất, số phiên đang mở."""
    return await staff.list_staff(session)


@staff_router.get("/next-code", response_model=staff.NextStaffCodeOut)
async def next_staff_code(_: StaffManager, session: SessionDep):
    """Mã NV dự kiến (không tiêu thụ sequence; tạo đồng thời có thể lệch)."""
    return await staff.next_staff_code(session)


@staff_router.post("", response_model=staff.StaffOut, status_code=status.HTTP_201_CREATED)
async def create_staff(data: staff.StaffCreateIn, principal: StaffManager, session: SessionDep):
    """Chỉ họ tên + mật khẩu; mã ``NV…`` + tên đăng nhập tự sinh."""
    return await staff.create_staff(session, _actor(principal), data)


@staff_router.patch("/{staff_id}", response_model=staff.StaffOut)
async def update_staff(
    staff_id: StaffId, data: staff.StaffUpdateIn, principal: StaffManager, session: SessionDep
):
    """Sửa họ tên; khóa (thu hồi mọi phiên – ``account_disabled``) / mở khóa. 404 E-STAFF-1."""
    return await staff.update_staff(session, _actor(principal), staff_id, data)


@staff_router.post("/{staff_id}/password", status_code=status.HTTP_204_NO_CONTENT)
async def reset_staff_password(
    staff_id: StaffId, data: staff.StaffPasswordIn, principal: StaffManager, session: SessionDep
):
    """Đặt lại mật khẩu: thu hồi mọi phiên (``password_changed``), gỡ khóa do nhập sai."""
    await staff.reset_staff_password(session, _actor(principal), staff_id, data.password)


@staff_router.get("/{staff_id}/sessions", response_model=list[staff.StaffSessionOut])
async def list_staff_sessions(staff_id: StaffId, _: StaffManager, session: SessionDep):
    """Thiết bị đang đăng nhập (loại máy / HĐH / trình duyệt), không trả IP. 404 E-STAFF-1."""
    return await staff.list_staff_sessions(session, staff_id)


@staff_router.get("/{staff_id}/sessions/history", response_model=list[staff.StaffSessionHistoryOut])
async def staff_session_history(
    staff_id: StaffId,
    _: StaffManager,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """Lịch sử đăng nhập: phiên đang mở + đã kết thúc, mới nhất trước; không IP. 404 E-STAFF-1."""
    return await staff.staff_session_history(session, staff_id, limit)


@staff_router.delete("/{staff_id}/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_staff_session(
    staff_id: StaffId, session_id: StaffSessionId, principal: StaffManager, session: SessionDep
):
    """Đăng xuất từ xa một phiên (``revoked_by_admin``). 404 E-STAFF-1 / E-STAFF-2."""
    await staff.revoke_staff_session(session, _actor(principal), staff_id, session_id)
