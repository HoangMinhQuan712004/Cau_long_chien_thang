from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from pydantic_core import PydanticCustomError

from app.core.config import settings
from app.modules.auth.models import AdminSession, Role
from app.modules.auth.utils import (
    DeviceType,
    normalize_phone,
    parse_user_agent,
    password_problems,
    password_rule_message,
)


def _valid_phone(value: str) -> str:
    phone = normalize_phone(value)
    if phone is None:
        raise PydanticCustomError("invalid_phone", "Số điện thoại không hợp lệ.")
    return phone


# SĐT chuẩn hóa 0xxxxxxxxx
Phone = Annotated[str, Field(max_length=20), AfterValidator(_valid_phone)]


def _strong_password(value: str) -> str:
    if problems := password_problems(value):
        # type riêng, không tiền tố "Value error" -> FE hiện nguyên câu
        raise PydanticCustomError("weak_password", password_rule_message(problems))
    return value


# Mật khẩu mới (đăng ký, tạo / đặt lại NV, đặt lại qua OTP, lệnh trên server)
NewPassword = Annotated[
    str,
    Field(
        max_length=128,
        description="≥ 8 ký tự, có ít nhất 1 chữ in hoa và 1 chữ số hoặc ký tự đặc biệt",
    ),
    AfterValidator(_strong_password),
]


def _full_name(value: str) -> str:
    name = " ".join(value.split())  # gộp khoảng trắng; chỉ toàn khoảng trắng -> lỗi (T-21-2)
    if not name:
        raise PydanticCustomError("blank_name", "Vui lòng nhập họ tên.")
    return name


FullName = Annotated[str, Field(min_length=1, max_length=100), AfterValidator(_full_name)]


class _In(BaseModel):
    # Không tự cắt khoảng trắng (mật khẩu giữ nguyên văn); trường lạ -> 422
    model_config = ConfigDict(extra="forbid")


class SignInIn(_In):
    """Ô "Số điện thoại hoặc tên đăng nhập" – chuẩn hóa ở service."""

    login: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    """Tài khoản khách – chỉ trả cho **chính người đó** (SĐT đầy đủ của mình)."""

    id: int
    phone: str | None
    phone_verified: bool
    username: str | None
    full_name: str
    google_email: str | None
    role: Role
    is_active: bool
    must_change_password: bool = Field(
        description="Tài khoản hội viên chưa đổi mật khẩu ban đầu -> chuyển trang đổi mật khẩu"
    )
    is_member: bool = Field(
        default=False,
        description="Có hồ sơ hội viên cùng SĐT (đã xác minh) -> vào được khu hội viên (T-016)",
    )
    phone_otp_ready: bool = Field(
        description="Web đang có kênh gửi mã tới SĐT; false -> không xác minh SĐT online được"
    )


class AdminAccountOut(BaseModel):
    """Thẻ tài khoản khu quản trị."""

    kind: Literal["admin", "staff"]
    display_name: str
    role_label: str
    staff_code: str | None = None
    must_change_password: bool = Field(
        description="Đang dùng mật khẩu được giao: FE chuyển sang màn đặt mật khẩu mới, các API "
        "quản trị khác trả 403 E-AUTH-25"
    )


class AdminProfileOut(BaseModel):
    """Hồ sơ của tôi (khu quản trị): SĐT chỉ trả cho chính người đó."""

    kind: Literal["admin", "staff"]
    full_name: str
    role_label: str
    staff_code: str | None = None
    username: str | None = None
    phone: str | None = None
    created_at: datetime
    session_expires_at: datetime
    avatar_url: str | None = Field(description="Đã gồm ?v={etag}; null -> hiện chữ cái")


class AdminAvatarOut(BaseModel):
    avatar_url: str


ADMIN_NAME_MAX = 50


def _admin_name(value: str) -> str:
    name = _full_name(value)  # gộp khoảng trắng trước, rồi mới đếm ký tự
    if len(name) > ADMIN_NAME_MAX:
        raise PydanticCustomError("name_too_long", f"Họ tên tối đa {ADMIN_NAME_MAX} ký tự.")
    return name


class AdminProfileIn(_In):
    """Admin tự sửa họ tên: tối đa 50 ký tự sau khi gộp khoảng trắng."""

    # max_length chỉ chặn chuỗi thô quá dài; giới hạn 50 kiểm sau khi gộp khoảng trắng
    full_name: Annotated[
        str,
        Field(
            min_length=1,
            max_length=255,
            json_schema_extra={"description": "Tối đa 50 ký tự sau khi gộp khoảng trắng"},
        ),
        AfterValidator(_admin_name),
    ]


class AdminPasswordChangeIn(_In):
    """Admin / NV tự đổi mật khẩu; luôn cần mật khẩu hiện tại."""

    current_password: str = Field(min_length=1, max_length=128)
    new_password: NewPassword


class AdminFirstPasswordIn(_In):
    """Thay mật khẩu được giao ở lần đăng nhập đầu: vừa nhập nó lúc đăng nhập nên không hỏi lại."""

    new_password: NewPassword


class SessionDeviceOut(BaseModel):
    """Phần chung của phiên quản trị hiện cho người dùng: thiết bị từ user agent, không IP."""

    id: int
    device_type: DeviceType
    os: str | None
    browser: str | None

    @staticmethod
    def fields_of(row: AdminSession) -> dict:
        device, os_name, browser = parse_user_agent(row.user_agent)
        return {"id": row.id, "device_type": device, "os": os_name, "browser": browser}


class MySessionOut(SessionDeviceOut):
    """Một nơi đang đăng nhập (Hồ sơ của tôi): không trả IP."""

    created_at: datetime
    expires_at: datetime
    is_current: bool


class RevokedOut(BaseModel):
    revoked: int


class _AdminSessionBase(BaseModel):
    account: AdminAccountOut
    expires_at: datetime


class AdminSessionOut(_AdminSessionBase):
    """``/admin/auth/me``: thêm quyền (đăng nhập không trả – FE gọi ``/me`` để dựng menu)."""

    perms: list[str] = Field(description="Mã quyền hiện có (FE ẩn / hiện menu theo quyền)")
    menu_order: list[str] = Field(description="Thứ tự menu chung (key ``MenuKey``), đủ mọi mục")
    avatar_url: str | None = Field(description="Đã gồm ?v={etag}; null -> hiện chữ cái")


class CustomerSignInOut(BaseModel):
    kind: Literal["member"] = "member"
    account: UserOut


class AdminSignInOut(_AdminSessionBase):
    kind: Literal["admin"] = "admin"


# ``kind`` quyết định FE đi khu nào (admin gồm nhân viên)
SignInOut = Annotated[CustomerSignInOut | AdminSignInOut, Field(discriminator="kind")]


def user_out(user) -> UserOut:
    return UserOut(
        id=user.id,
        phone=user.phone,
        phone_verified=user.phone_verified_at is not None,
        username=user.username,
        full_name=user.full_name,
        google_email=user.google_email,
        role=user.role,
        is_active=user.is_active,
        must_change_password=user.must_change_password,
        phone_otp_ready=settings.otp_channel_ready,
    )


# ---------- OTP: quên mật khẩu, xác minh SĐT ----------

OtpDigits = Annotated[str, Field(pattern=r"^\d{6}$")]


class PhoneIn(_In):
    phone: Phone


# Đường nhận mã quên mật khẩu
ResetChannel = Literal["email", "phone"]


class ResetRequestIn(PhoneIn):
    channel: ResetChannel | None = Field(
        default=None,
        description="Khách chọn nhận mã qua đâu; chỉ gửi đúng đường đó. Không gửi = tự chọn",
    )


class ResetChannelsOut(BaseModel):
    """Đường web đang gửi được mã quên mật khẩu – chung cho cả web, không theo SĐT."""

    email: bool
    phone: bool


class OtpSentOut(BaseModel):
    resend_after: int = Field(description="Giây tới lúc được gửi lại mã")
    test_otp: str | None = Field(
        default=None,
        description="Chỉ khi OTP_TEST_MODE (link dev; production cấm bật), mọi tài khoản; "
        "mã đi email mà đã cấu hình SMTP thì null",
    )


class PhoneOtpIn(_In):
    phone: Phone
    otp: OtpDigits


class ResetTokenOut(BaseModel):
    reset_token: str


class PasswordChangeIn(_In):
    """Đổi mật khẩu của khách; ``current_password`` không cần khi đang bắt đổi lần đầu."""

    new_password: NewPassword
    current_password: str | None = Field(default=None, max_length=128)


class ResetConfirmIn(_In):
    reset_token: str = Field(min_length=1, max_length=128)
    password: NewPassword


# ---------- Xác minh email hồ sơ ----------


class EmailCodeIn(_In):
    """Mã luôn gửi tới email **đang lưu**; ``email`` chỉ để so với địa chỉ người dùng đang thấy."""

    current_password: str = Field(min_length=1, max_length=128)
    email: str = Field(
        min_length=1,
        max_length=254,
        description="Email hồ sơ đang hiện trên màn hình; khác email đang lưu -> 409 E-AUTH-39",
    )


class EmailOtpIn(_In):
    otp: OtpDigits


# ---------- Google, xác minh SĐT của khách ----------


class GoogleSignInIn(_In):
    credential: str = Field(min_length=1, max_length=4096, description="ID token của Google")


class PhoneVerifyOut(BaseModel):
    merged: bool = Field(description="SĐT đã thuộc tài khoản khác -> đã gộp tài khoản Google vào")
    password_cleared: bool = Field(
        description="Gộp vào tài khoản có mật khẩu -> mật khẩu đó đã bị hủy (đăng nhập bằng Google "
        "hoặc Quên mật khẩu)"
    )
    account: UserOut
    became_member: bool = Field(
        default=False, description="Vừa thành hội viên ở lần xác minh này (T-021 R1)"
    )
    member_code: str | None = Field(default=None, description="Mã HV của tài khoản (nếu có)")


# ---------- Đăng ký 2 bước bằng OTP (T-021) ----------


class RegisterRequestIn(_In):
    full_name: FullName
    phone: Phone
    password: NewPassword


class RegisterVerifyIn(_In):
    phone: Phone
    otp: OtpDigits


class RegisterOut(BaseModel):
    account: UserOut
    member_code: str = Field(description="Mã HV – tài khoản đăng ký xong là hội viên (R1)")
    upgraded_from_temp: bool = Field(
        description="SĐT đã có hồ sơ tạm -> nâng lên hội viên, giữ lịch sử đặt sân"
    )
