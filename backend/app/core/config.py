import base64
import binascii
from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _valid_fernet_key(key: str) -> bool:
    try:
        return len(base64.urlsafe_b64decode(key.encode())) == 32 and len(key) == 44
    except (ValueError, binascii.Error):
        return False


# SĐT Admin mẫu (link dev, máy local) – không bao giờ dùng trên production
SAMPLE_ADMIN_PHONE = "0912345678"


class Settings(BaseSettings):
    # hide_input_in_errors: lỗi cấu hình lúc khởi động không in giá trị env (DATABASE_URL, khóa…)
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    APP_NAME: str = "Cau Long API"
    # development (máy dev) | staging (link dev công khai) | production.
    # Giá trị khác -> không khởi động.
    ENV: Literal["development", "staging", "production"] = "development"
    API_PREFIX: str = "/api/v1"

    DATABASE_URL: str = "postgresql+asyncpg://caulong:caulong@localhost:5432/caulong"
    # Kết nối DB của MỖI tiến trình API / worker. (DB_POOL_SIZE + DB_MAX_OVERFLOW) x số tiến trình
    # phải < max_connections của Postgres (mặc định 100)
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 5
    REDIS_URL: str = "redis://localhost:6379/0"

    # Auth
    SECRET_KEY: str = "change-me"
    ACCESS_TOKEN_MINUTES: int = 30
    # Mỗi lần refresh cấp token mới -> chỉ đăng xuất khi 30 ngày không mở (T-077)
    REFRESH_TOKEN_DAYS: int = 30
    COOKIE_DOMAIN: str | None = None
    COOKIE_SECURE: bool = False

    CORS_ORIGINS: list[str] = ["http://localhost:3000"]

    # Bảo mật (ADR-004)
    # Origin được phép gửi request ghi kèm cookie phiên (chống CSRF):
    # site prod / dev / localhost dev
    ALLOWED_ORIGINS: list[str] = ["http://localhost:3000"]
    # Số proxy tin cậy GHI X-Forwarded-For trước API để lấy IP thật của khách.
    # Prod/dev (Caddy -> Next -> API) = 1: chỉ Caddy ghi XFF, Next không nối thêm.
    # 0 = dùng IP kết nối trực tiếp.
    TRUSTED_PROXY_COUNT: int = 0
    RATE_LIMIT_ENABLED: bool = True
    # Giới hạn chung toàn API. Khách cùng WiFi sân / cùng mạng 4G ra chung một IP, nên trần theo IP
    # rộng; ai đã đăng nhập (JWT) có thêm bộ đếm riêng của mình.
    RATE_LIMIT_PER_MINUTE: int = 120  # mỗi khách / hội viên đã đăng nhập
    RATE_LIMIT_IP_PER_MINUTE: int = 1200  # mỗi IP
    # Webhook báo tiền: cổng gửi từ vài IP, bị 429 là mất xác nhận thanh toán (đã có chữ ký HMAC)
    RATE_LIMIT_WEBHOOK_PER_MINUTE: int = 6000
    # Trang đặt sân của khách, theo IP
    WEB_CALENDAR_IP_PER_MINUTE: int = 300
    WEB_CHECKOUT_IP_PER_10_MINUTES: int = 100
    WEB_CHECKOUT_STATUS_IP_PER_MINUTE: int = 600
    # Màn hình TV (/tv): số websocket công khai mở cùng lúc của MỖI tiến trình API
    TV_LIVE_MAX_CONNECTIONS: int = 20
    TV_LIVE_MAX_PER_IP: int = 5  # trong đó của một IP (mọi TV ở sân thường chung một IP)
    # Mã trong link màn hình TV suy ra từ SECRET_KEY + số này: tăng lên thì link cũ hết dùng
    TV_LINK_VERSION: int = 1
    MAX_BODY_BYTES: int = 64 * 1024
    # Ảnh đại diện hội viên (T-016): tệp ≤ 5 MB; body multipart được thêm 64 KB cho phần đầu
    AVATAR_MAX_BYTES: int = 5 * 1024 * 1024

    # Booking engine: mỗi bản chạy phục vụ một tenant
    TENANT_ID: int = 1

    # Nghiệp vụ sân
    TIMEZONE: str = "Asia/Ho_Chi_Minh"
    # Giờ mở cửa, khung, giữ chỗ… cấu hình theo sân trong booking engine (T-005, T-006)

    # Đặt online + SePay (T-008, ADR-007): dự phòng khi Admin chưa lưu cài đặt trên trang (T-012).
    SEPAY_BANK_CODE: str = ""  # mã NH cho qr.sepay.vn (vd "Vietcombank")
    SEPAY_BANK_NAME: str = ""
    SEPAY_ACCOUNT_NUMBER: str = ""
    SEPAY_ACCOUNT_NAME: str = ""
    SEPAY_WEBHOOK_SECRET: str = ""
    # 0 = không chặn theo tuổi timestamp (ADR-001 §2); > 0: lệch quá số giây này -> 401
    SEPAY_TIMESTAMP_TOLERANCE_SECONDS: int = 0
    ONLINE_HOLD_MINUTES: int = 5
    # Ân hạn nhận tiền báo trễ sau khi hết giữ chỗ (khung mở lại ngay từ hạn; ai lấy trước thì hoàn)
    ONLINE_HOLD_GRACE_SECONDS: int = 60
    # Chỉ dev/staging: POST /payments/dev/simulate. ENV=production + bật -> app không khởi động
    PAYMENTS_SIMULATE: bool = False
    # Khóa mã hóa khóa webhook lưu trong DB (T-012): Fernet = 32 byte base64 urlsafe (44 ký tự).
    # Bắt buộc ở staging/production; development thiếu -> sinh tạm + cảnh báo.
    PAYMENTS_ENCRYPTION_KEY: str | None = None

    # Đăng nhập, phiên, OTP (T-013, ADR-008)
    # Phiên Admin / nhân viên trượt (T-077): hết hạn sau N ngày không dùng, tự gia hạn tối đa
    # một lần mỗi giờ; không có hạn tuyệt đối (đăng xuất / đổi MK / khóa / thu hồi vẫn đá phiên)
    ADMIN_SESSION_IDLE_DAYS: int = 30
    LOGIN_MAX_ATTEMPTS: int = 5  # sai liên tiếp N lần -> tạm khóa tài khoản
    LOGIN_LOCK_MINUTES: int = 15
    # Login không tồn tại: nhớ chuỗi lần sai bấy lâu (tài khoản thật đếm "liên tiếp" không hạn)
    LOGIN_GHOST_STREAK_HOURS: int = 24
    LOGIN_IP_MAX_ATTEMPTS: int = 20  # sai từ một IP trong cửa sổ -> chặn IP
    LOGIN_IP_WINDOW_MINUTES: int = 15
    REGISTER_IP_MAX_PER_HOUR: int = 60
    OTP_TTL_MINUTES: int = 5
    OTP_MAX_ATTEMPTS: int = 5  # nhập sai N lần -> mã chết
    OTP_RESEND_SECONDS: int = 60
    OTP_MAX_PER_HOUR: int = 5  # mỗi SĐT (kể cả SĐT chưa có tài khoản)
    OTP_IP_MAX_PER_HOUR: int = 100  # nhiều khách 4G ra chung một IP
    OTP_RESET_TOKEN_MINUTES: int = 10  # hạn đặt mật khẩu mới sau khi nhập đúng mã
    BOOKING_PHONE_TOKEN_MINUTES: int = 30  # hạn phone_token của đặt online
    # Mật khẩu ban đầu (= SĐT) của tài khoản hội viên sân tạo: quá N ngày chưa đổi -> phải Quên MK
    MEMBER_INITIAL_PASSWORD_DAYS: int = 3
    # Chỉ link dev / máy dev: mã OTP của khách trả trong response; production + bật -> dừng
    OTP_TEST_MODE: bool = False
    # Zalo ZNS (gửi OTP tới SĐT) – làm sau; thiếu -> production tạm ngưng đăng ký + đặt online
    ZALO_APP_ID: str = ""
    ZALO_SECRET_KEY: str = ""
    ZALO_REFRESH_TOKEN: str = ""
    ZALO_TEMPLATE_OTP: str = ""
    # Gửi mã quên mật khẩu / xác minh email từ Gmail của sân. Thiếu user hoặc mật khẩu -> coi như
    # chưa có kênh email. ``SMTP_PASSWORD``: **mật khẩu ứng dụng** Google, không phải mật khẩu Gmail
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587  # STARTTLS bắt buộc; 465 = TLS ngay từ đầu
    SMTP_USER: str = ""  # cũng là địa chỉ gửi
    SMTP_PASSWORD: str = Field(default="", repr=False)
    SMTP_FROM_NAME: str = ""  # tên người gửi; trống -> tên sân trong Cài đặt
    EMAIL_OTP_TTL_MINUTES: int = 10  # thư có thể đến chậm
    # Gmail thường giới hạn khoảng 500 thư / ngày; vượt thì Google khóa gửi
    EMAIL_MAX_PER_DAY: int = 400
    # Mỗi SĐT, chỉ khi đã cấu hình email: một số không làm hết trần chung và không dội thư vào hộp
    # thư người khác. Quên mật khẩu đếm riêng, xác minh email đếm cả hai -> tối đa 20 mã / SĐT
    OTP_MAX_PER_DAY: int = 10
    # Client ID Google (công khai); trống -> tắt đăng nhập Google
    GOOGLE_CLIENT_ID: str = ""
    # Thông báo đẩy Web Push (T-076, ADR-015). Thiếu khóa -> /push/config enabled=false.
    # Khóa base64url (khóa riêng 32 byte, khóa công khai 65 byte) – sinh bằng
    # ``python -m app.scripts.vapid_keys``; đổi khóa thì mọi thiết bị phải bật lại.
    VAPID_PUBLIC_KEY: str = ""
    VAPID_PRIVATE_KEY: str = ""
    # ``mailto:`` hoặc URL web; trống -> origin https đầu tiên trong ALLOWED_ORIGINS
    VAPID_SUBJECT: str = ""

    # Máy đo tốc độ ShuttleTrack (module device_link). ``MQTT_HOST`` trống -> tắt hẳn: worker không
    # nối broker, không phát lệnh trận, không ghi mốc kỷ lục vào Redis.
    MQTT_HOST: str = ""
    MQTT_PORT: int = 1883
    MQTT_USERNAME: str = ""
    MQTT_PASSWORD: str = ""
    MQTT_TLS: bool = False
    # Phải trùng ``live.mqtt.topic_prefix`` của ShuttleTrack. Hai môi trường (dev, production) dùng
    # chung một broker thì mỗi bên một prefix và một client id riêng.
    MQTT_TOPIC_PREFIX: str = "badminton"
    MQTT_CLIENT_ID: str = "caulong-server"
    # Khóa Redis ShuttleTrack đọc mốc kỷ lục (``live.redis.key_prefix``), ghi vào ``REDIS_URL``
    RECORD_MARK_PREFIX: str = "badminton:record"
    # Chỉ cho demo: nhận lệnh ``records.reset`` của máy đo (nút "Đặt lại đỉnh" trên ShuttleTrack) ->
    # số đo máy đo HÔM NAY của sân đó chuyển sang "bị từ chối" (không xóa), mốc kỷ lục tính lại.
    # Trái quy tắc E-REC-2 (số đo máy đo không sửa được) nên mặc định tắt; production không bật.
    DEVICE_RECORD_RESET: bool = False
    # Video kỷ lục máy đo cắt: ``/api/v1/clips/{bucket}/{key}`` chuyển tiếp tới MinIO của máy đo
    # để link là ``https`` cùng domain web.
    # ``CLIPS_ORIGIN`` trống -> tắt (404). Bucket phải đọc công khai.
    CLIPS_ORIGIN: str = ""  # http://<máy chủ MinIO>:9000
    CLIPS_BUCKET: str = "badminton-clips"
    # Xem lại video của sân (module court_videos): bucket riêng của máy đo, đọc bằng tài khoản MinIO
    # chỉ đọc. ``COURT_VIDEOS_ORIGIN`` trống -> danh sách vẫn có, file trả 404.
    COURT_VIDEOS_ORIGIN: str = ""  # http://<máy chủ MinIO>:9000
    COURT_VIDEOS_BUCKET: str = "badminton-videos"
    COURT_VIDEOS_ACCESS_KEY: str = ""
    COURT_VIDEOS_SECRET_KEY: str = ""

    # Admin đầu tiên: migration gán SĐT này cho Admin chưa có SĐT; seed tạo Admin khi chưa có.
    # Production phải đặt rõ SĐT thật (mặc định / SĐT mẫu -> migration + seed dừng)
    FIRST_ADMIN_PHONE: str = SAMPLE_ADMIN_PHONE
    FIRST_ADMIN_PASSWORD: str = "Admin@12345"

    @field_validator("SMTP_USER", "SMTP_PASSWORD")
    @classmethod
    def _no_spaces(cls, value: str) -> str:
        """Google hiện mật khẩu ứng dụng thành 4 nhóm cách nhau – dán nguyên vẫn dùng được."""
        return "".join(value.split())

    @model_validator(mode="after")
    def _check_deployed(self):
        if self.is_deployed and (self.SECRET_KEY == "change-me" or len(self.SECRET_KEY) < 32):
            raise ValueError(f"SECRET_KEY phải được đặt (>= 32 ký tự) khi ENV={self.ENV}")
        if self.is_production and self.PAYMENTS_SIMULATE:
            raise ValueError("PAYMENTS_SIMULATE không được bật khi ENV=production")
        if self.is_production and self.OTP_TEST_MODE:
            raise ValueError("OTP_TEST_MODE không được bật khi ENV=production")
        if self.is_deployed and not _valid_fernet_key(self.PAYMENTS_ENCRYPTION_KEY or ""):
            raise ValueError(
                f"PAYMENTS_ENCRYPTION_KEY phải là 32 byte base64 urlsafe khi ENV={self.ENV}"
            )
        return self

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.TIMEZONE)

    @property
    def is_production(self) -> bool:
        return self.ENV == "production"

    @property
    def first_admin_phone_is_sample(self) -> bool:
        """Production mà ``FIRST_ADMIN_PHONE`` không đặt rõ (đang lấy mặc định) hoặc là SĐT mẫu."""
        if not self.is_production:
            return False
        digits = "".join(ch for ch in self.FIRST_ADMIN_PHONE if ch.isdigit())
        sample = SAMPLE_ADMIN_PHONE.removeprefix("0")
        return "FIRST_ADMIN_PHONE" not in self.model_fields_set or digits in (
            "0" + sample,
            "84" + sample,
        )

    @property
    def zalo_configured(self) -> bool:
        return all(
            (
                self.ZALO_APP_ID,
                self.ZALO_SECRET_KEY,
                self.ZALO_REFRESH_TOKEN,
                self.ZALO_TEMPLATE_OTP,
            )
        )

    @property
    def otp_channel_ready(self) -> bool:
        """Có đường gửi OTP tới **SĐT**: Zalo đủ cấu hình hoặc chế độ thử (dev). Email không tính:
        mã qua email không chứng minh giữ SĐT nên không mở đăng ký, gắn SĐT, đặt online."""
        return self.zalo_configured or self.OTP_TEST_MODE

    @property
    def email_configured(self) -> bool:
        return bool(self.SMTP_USER and self.SMTP_PASSWORD)

    @property
    def email_code_ready(self) -> bool:
        """Hội viên xin được mã xác minh email: đã cấu hình gửi thư, hoặc chế độ thử (mã hiện trên
        màn hình) để thử trên link dev khi chưa có mật khẩu ứng dụng."""
        return self.email_configured or self.OTP_TEST_MODE

    @property
    def device_link_enabled(self) -> bool:
        return bool(self.MQTT_HOST)

    @property
    def push_enabled(self) -> bool:
        return bool(self.VAPID_PUBLIC_KEY and self.VAPID_PRIVATE_KEY)

    @property
    def vapid_subject(self) -> str:
        if self.VAPID_SUBJECT:
            return self.VAPID_SUBJECT
        web = next((o for o in self.ALLOWED_ORIGINS if o.startswith("https://")), None)
        return web or "https://chienthang.superbai.vip"

    @property
    def is_deployed(self) -> bool:
        """Chạy trên server (link dev hoặc production): kiểm SECRET_KEY, tắt /docs."""
        return self.ENV in ("staging", "production")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
