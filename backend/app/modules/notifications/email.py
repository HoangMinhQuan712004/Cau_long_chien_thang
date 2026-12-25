"""Gửi mã qua email (chạy trong worker): soạn thư riêng, vận chuyển riêng.

Vận chuyển hiện là SMTP của Gmail (``_deliver``). Cổng SMTP của VPS bị chặn thì chỉ thay hàm đó
(vd Gmail API qua HTTPS); phần soạn thư và job không đổi.

Lỗi ra ngoài module luôn là ``EmailSendError``: thông điệp của ``smtplib`` có thể chứa địa chỉ, câu
trả lời của máy chủ… nên không giữ lỗi gốc, chỉ giữ tên loại lỗi + mã SMTP.
"""

import asyncio
import contextlib
import smtplib
import ssl
from datetime import datetime
from email.errors import MessageError
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import localtime, make_msgid
from html import escape

from app.core.config import settings

TIMEOUT_SECONDS = 15  # cho mỗi bước nối / gửi / chờ trả lời
SSL_PORT = 465  # TLS ngay từ đầu; cổng khác bắt buộc STARTTLS

# Mục đích của mã (``OtpPurpose``) -> việc ghi trong thư
ACTIONS = {"password_reset": "đặt lại mật khẩu", "email_verify": "xác minh email"}


class EmailSendError(Exception):
    """Chưa gửi được. ``retryable``: lỗi mạng / máy chủ bận – thử lại có thể được."""

    def __init__(self, reason: str, *, retryable: bool = False) -> None:
        super().__init__(reason)
        self.retryable = retryable


def _one_line(text: str) -> str:
    """Một dòng, không ký tự điều khiển – không chèn được tiêu đề thư."""
    return "".join(ch for ch in " ".join(text.split()) if ch.isprintable())


def _address(display_name: str, addr_spec: str) -> Address | None:
    try:
        address = Address(display_name=display_name, addr_spec=addr_spec)
    except (ValueError, IndexError, MessageError):
        return None
    return address if address.username and address.domain else None


def compose_otp(
    to: str, otp: str, purpose: str, expires_at: datetime, site_name: str
) -> EmailMessage:
    """Thư tiếng Việt, bản chữ thường + HTML; không link, không ảnh, không SĐT."""
    site = _one_line(site_name)
    sender = _address(_one_line(settings.SMTP_FROM_NAME) or site, settings.SMTP_USER)
    if sender is None:
        raise EmailSendError("SMTP_USER không phải địa chỉ email")
    recipient = _address("", to)
    if recipient is None:
        raise EmailSendError("địa chỉ nhận không hợp lệ")
    action = ACTIONS[purpose]
    until = f"{expires_at.astimezone(settings.tz):%H:%M ngày %d/%m/%Y}"
    intro = f"Mã {action} tại {site} của bạn là:"
    expiry = f"Mã dùng được đến {until} (giờ Việt Nam) và chỉ dùng một lần."
    warning = (
        "Nếu không phải bạn yêu cầu thì bỏ qua thư này. "
        "Đừng đưa mã cho ai, kể cả người tự nhận là nhân viên của sân."
    )
    message = EmailMessage()
    message["Subject"] = f"Mã {action} – {site}"
    message["From"] = sender
    message["To"] = recipient
    message["Date"] = localtime()
    message["Message-ID"] = make_msgid(domain=sender.domain)
    message["Auto-Submitted"] = "auto-generated"
    message.set_content(
        f"{intro}\n\n{otp}\n\n{expiry}\n\n{warning}\n\n{site}\n", cte="quoted-printable"
    )
    message.add_alternative(
        '<!doctype html><html lang="vi"><body style="font-family:Arial,sans-serif;color:#111">'
        f"<p>{escape(intro)}</p>"
        f'<p style="font-size:28px;font-weight:bold;letter-spacing:6px">{otp}</p>'
        f"<p>{escape(expiry)}</p><p>{escape(warning)}</p><p>{escape(site)}</p></body></html>\n",
        subtype="html",
        cte="quoted-printable",
    )
    return message


def _failure(error: Exception) -> EmailSendError:
    """Phân loại lỗi vận chuyển; không bao giờ chép thông điệp của lỗi gốc."""
    kind = type(error).__name__
    code = None
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        code = max(refused[0] for refused in error.recipients.values())
    elif isinstance(error, smtplib.SMTPResponseException):
        code = error.smtp_code
    if code is not None:
        temporary = 400 <= code < 500
        if isinstance(error, smtplib.SMTPAuthenticationError) and not temporary:
            return EmailSendError(
                f"máy chủ thư từ chối đăng nhập (mã {code}): kiểm SMTP_USER và SMTP_PASSWORD "
                "(mật khẩu ứng dụng Google)"
            )
        return EmailSendError(f"{kind}, mã {code}", retryable=temporary)
    if isinstance(error, smtplib.SMTPServerDisconnected):
        return EmailSendError(kind, retryable=True)
    # SMTPException cũng là OSError: thiếu STARTTLS, không có cách đăng nhập… thử lại vô ích
    permanent = isinstance(error, (smtplib.SMTPException, ssl.SSLCertVerificationError))
    return EmailSendError(kind, retryable=isinstance(error, OSError) and not permanent)


def _deliver(message: EmailMessage) -> None:
    """SMTP + mật khẩu ứng dụng; kiểm chứng chỉ và tên máy. Không có STARTTLS -> không đăng nhập."""
    tls = ssl.create_default_context()
    host, port = settings.SMTP_HOST, settings.SMTP_PORT
    if port == SSL_PORT:
        client = smtplib.SMTP_SSL(host, port, timeout=TIMEOUT_SECONDS, context=tls)
    else:
        client = smtplib.SMTP(host, port, timeout=TIMEOUT_SECONDS)
    try:
        if port != SSL_PORT:
            client.starttls(context=tls)
        client.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        client.send_message(message)
        # Máy chủ đã nhận thư: lỗi lúc chào tạm biệt không được tính là chưa gửi
        with contextlib.suppress(Exception):
            client.quit()
    finally:
        client.close()


async def send_otp(to: str, otp: str, purpose: str, expires_at: datetime, site_name: str) -> None:
    """Gửi mã; không gửi được -> ``EmailSendError``. **Không ghi log** ở đây."""
    if not settings.email_configured:
        raise EmailSendError("chưa cấu hình SMTP_USER / SMTP_PASSWORD")
    message = compose_otp(to, otp, purpose, expires_at, site_name)
    failure = None
    try:
        await asyncio.to_thread(_deliver, message)
    except Exception as e:
        failure = _failure(e)
    if failure is not None:  # ném ngoài khối except: traceback không kèm lỗi gốc
        raise failure
