"""Gửi mã qua email: cấu hình, soạn thư, SMTP (máy chủ giả tại máy), job ``send_email_otp``.

Không cần DB: chạy riêng được bằng ``pytest --noconftest tests/test_email_sending.py``.
"""

import logging
import re
import socket
import ssl
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from arq import Retry

from app.core.config import Settings, settings
from app.core.queue import SecretArg
from app.modules.auth import site_info
from app.modules.notifications import email
from app.workers import worker
from tests.fake_smtp import FakeSmtp, make_cert

USER = "san.cau.long@gmail.com"
PASSWORD = "qzxwvkjhgfdsmnbt"  # không trùng chuỗi con của SECRET_KEY ở CI
TO = "khach.hang@example.com"
OTP = "482913"
SITE = "Sân Cầu Lông Chiến Thắng"
EXPIRES = datetime(2026, 12, 25, 7, 35, tzinfo=UTC)  # 14:35 giờ VN


@pytest.fixture(scope="module")
def cert(tmp_path_factory):
    return make_cert(tmp_path_factory.mktemp("smtp"))


@pytest.fixture
def smtp(cert, monkeypatch):
    """Máy chủ giả + cấu hình trỏ vào nó; client tin đúng chứng chỉ tự ký này."""
    real = ssl.create_default_context
    monkeypatch.setattr(email.ssl, "create_default_context", lambda: real(cafile=cert))
    with FakeSmtp(cert) as server:
        configure(monkeypatch, server.port)
        yield server


def configure(monkeypatch, port: int, **values) -> None:
    config = {
        "SMTP_HOST": "127.0.0.1",
        "SMTP_PORT": port,
        "SMTP_USER": USER,
        "SMTP_PASSWORD": PASSWORD,
        "SMTP_FROM_NAME": "",
        **values,
    }
    for name, value in config.items():
        monkeypatch.setattr(settings, name, value)


async def send(to: str = TO, purpose: str = "password_reset", site: str = SITE) -> None:
    await email.send_otp(to, OTP, purpose, EXPIRES, site)


async def failure(**kwargs) -> email.EmailSendError:
    with pytest.raises(email.EmailSendError) as caught:
        await send(**kwargs)
    return caught.value


def bodies(message) -> tuple[str, str]:
    return tuple(message.get_body((kind,)).get_content() for kind in ("plain", "html"))


# ------------------------------------------------------------------ cấu hình


def test_email_needs_user_and_password():
    assert Settings(_env_file=None).email_configured is False
    assert Settings(_env_file=None, SMTP_USER=USER).email_configured is False
    assert Settings(_env_file=None, SMTP_PASSWORD=PASSWORD).email_configured is False
    config = Settings(_env_file=None, SMTP_USER=USER, SMTP_PASSWORD=PASSWORD)
    assert config.email_configured is True
    assert PASSWORD not in repr(config)
    assert (config.SMTP_HOST, config.SMTP_PORT) == ("smtp.gmail.com", 587)


def test_app_password_spaces_are_removed():
    config = Settings(
        _env_file=None, SMTP_USER=f" {USER} ", SMTP_PASSWORD=" qzxw vkjh gfds\xa0mnbt "
    )
    assert (config.SMTP_USER, config.SMTP_PASSWORD) == (USER, PASSWORD)


def test_blank_password_is_not_a_channel():
    assert Settings(_env_file=None, SMTP_USER=USER, SMTP_PASSWORD="   ").email_configured is False


def test_email_never_opens_the_phone_channel():
    """E-7: có email thì đặt lại mật khẩu được, đăng ký / đặt online vẫn cần kênh SĐT."""
    config = Settings(_env_file=None, SMTP_USER=USER, SMTP_PASSWORD=PASSWORD)
    assert config.otp_channel_ready is False
    assert config.reset_channel_ready is True
    assert Settings(_env_file=None).reset_channel_ready is False
    assert Settings(_env_file=None, OTP_TEST_MODE=True).reset_channel_ready is True


# ------------------------------------------------------------------ gửi thật tới máy chủ giả


async def test_sends_over_starttls_after_login(smtp):
    await send()
    [message] = smtp.messages
    assert message["To"] == TO and USER in message["From"] and SITE in message["From"]
    assert smtp.logins == [(USER, PASSWORD)]
    # Không lệnh nào mang mật khẩu / địa chỉ / nội dung đi trước khi mã hóa
    assert {verb for verb, secure in smtp.commands if not secure} == {"EHLO", "STARTTLS"}


async def test_port_465_uses_tls_from_the_start(cert, monkeypatch, smtp):
    with FakeSmtp(cert, implicit_tls=True) as server:
        monkeypatch.setattr(email, "SSL_PORT", server.port)
        configure(monkeypatch, server.port)
        await send()
    assert len(server.messages) == 1
    assert "STARTTLS" not in {verb for verb, _ in server.commands}


async def test_plain_text_server_is_refused(cert, monkeypatch, smtp):
    with FakeSmtp(cert, starttls=False) as server:
        configure(monkeypatch, server.port)
        error = await failure()
    assert error.retryable is False
    assert server.logins == [] and server.messages == []


async def test_untrusted_certificate_is_refused(cert, monkeypatch):
    with FakeSmtp(cert) as server:
        configure(monkeypatch, server.port)
        error = await failure()  # ngữ cảnh TLS mặc định không tin chứng chỉ tự ký
    assert error.retryable is False and server.logins == []


async def test_certificate_for_another_host_is_refused(tmp_path, monkeypatch):
    other = make_cert(tmp_path, ip="192.0.2.1")
    real = ssl.create_default_context
    monkeypatch.setattr(email.ssl, "create_default_context", lambda: real(cafile=other))
    with FakeSmtp(other) as server:
        configure(monkeypatch, server.port)
        error = await failure()
    assert error.retryable is False and server.logins == []


@pytest.mark.parametrize(
    ("replies", "retryable"),
    [
        ({"AUTH": "535 5.7.8 Username and Password not accepted"}, False),
        ({"AUTH": "454 4.7.0 Temporary authentication failure"}, True),
        ({"MAIL": "421 4.7.0 Try again later"}, True),
        ({"MAIL": "550 5.4.5 Daily user sending limit exceeded"}, False),
        ({"RCPT": f"450 4.2.1 <{TO}> busy"}, True),
        ({"RCPT": f"550 5.1.1 <{TO}> no such user"}, False),
        ({"DATA_END": "451 4.3.0 later"}, True),
        ({"DATA_END": "552 5.7.0 blocked"}, False),
        ({"MAIL": None}, True),  # rớt kết nối
    ],
)
async def test_failures_say_whether_to_retry_and_hide_details(smtp, replies, retryable):
    smtp.replies.update(replies)
    error = await failure()
    assert error.retryable is retryable
    assert not leaked(str(error))
    # Lỗi gốc của smtplib (có địa chỉ, câu trả lời của máy chủ) không đi kèm vào traceback
    assert error.__cause__ is None and error.__context__ is None


async def test_wrong_app_password_names_the_settings_to_check(smtp):
    smtp.replies["AUTH"] = "535 5.7.8 bad"
    error = await failure()
    assert "535" in str(error) and "SMTP_PASSWORD" in str(error)


async def test_connection_refused_is_retryable(smtp, monkeypatch):
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))  # có cổng nhưng không ai nghe
        configure(monkeypatch, unused.getsockname()[1])
        assert (await failure()).retryable is True


async def test_bad_goodbye_after_delivery_is_not_a_failure(smtp):
    """Máy chủ đã nhận thư: lỗi ở QUIT mà báo hỏng thì khách nhận hai thư."""
    smtp.replies["QUIT"] = None
    await send()
    assert len(smtp.messages) == 1


async def test_not_configured(monkeypatch, smtp):
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "")
    assert (await failure()).retryable is False
    assert smtp.commands == []


# ------------------------------------------------------------------ nội dung thư


@pytest.mark.parametrize(
    ("purpose", "words"),
    [("password_reset", "đặt lại mật khẩu"), ("email_verify", "xác minh email")],
)
async def test_message_says_code_expiry_and_warning(smtp, purpose, words):
    await send(purpose=purpose)
    [message] = smtp.messages
    assert words in message["Subject"] and SITE in message["Subject"]
    assert OTP not in message["Subject"]  # mã không hiện ở thông báo màn hình khóa
    for body in bodies(message):
        for expected in (OTP, SITE, words, "14:35", "25/12/2026", "bỏ qua thư này", "Đừng đưa mã"):
            assert expected in body
        assert not re.search(r"https?:|<a\b|<img\b|www\.", body)


NASTY = "Sân A\r\nBcc: ke.gian@example.com\u2028X-Them: 1\x00"


@pytest.mark.parametrize("where", ["site", "from_name"])
async def test_line_breaks_cannot_inject_headers(smtp, monkeypatch, where):
    if where == "from_name":
        monkeypatch.setattr(settings, "SMTP_FROM_NAME", NASTY)
    await send(site=NASTY if where == "site" else SITE)
    [message] = smtp.messages
    assert message["Bcc"] is None and message["X-Them"] is None
    assert message["To"] == TO
    assert [verb for verb, _ in smtp.commands].count("RCPT") == 1


@pytest.mark.parametrize(
    "address",
    ["a@example.com\r\nBcc: b@example.com", "a@example.com, b@example.com", "khong-phai-email", ""],
)
async def test_bad_recipient_is_refused_before_connecting(smtp, address):
    error = await failure(to=address)
    assert error.retryable is False and smtp.commands == []
    assert "example.com" not in str(error)


async def test_non_ascii_recipient(smtp):
    await send(to="khách@example.com")
    assert smtp.messages[0]["To"] == "khách@example.com"


async def test_site_name_is_escaped_in_html(smtp):
    await send(site='<img src="x">')
    [message] = smtp.messages
    assert "<img" not in bodies(message)[1]


async def test_from_name_setting_wins(smtp, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_FROM_NAME", "Sân Chiến Thắng, Hà Nội")
    await send()
    [message] = smtp.messages
    [sender] = message["From"].addresses
    assert (sender.display_name, sender.addr_spec) == ("Sân Chiến Thắng, Hà Nội", USER)


# ------------------------------------------------------------------ job trong worker


def leaked(text: str) -> bool:
    return any(secret in text for secret in (OTP, PASSWORD, TO, USER, "khach.hang"))


def code_row(**changes) -> SimpleNamespace:
    values = {
        "email": TO,
        "purpose": "password_reset",
        "used_at": None,
        "token_hash": None,
        "expires_at": datetime.now(UTC) + timedelta(minutes=10),
        **changes,
    }
    return SimpleNamespace(**values)


@pytest.fixture
def stored(monkeypatch):
    """Dòng ``otp_codes`` mà job đọc được (thay DB)."""
    rows: dict[int, SimpleNamespace] = {}

    @asynccontextmanager
    async def session():
        async def get(_model, code_id):
            return rows.get(code_id)

        yield SimpleNamespace(get=get)

    async def site_name(_session) -> str:
        return SITE

    monkeypatch.setattr(worker, "SessionLocal", session)
    monkeypatch.setattr(site_info, "site_name", site_name)
    return rows


async def job(code_id: int = 1, job_try: int = 1):
    return await worker.send_email_otp({"job_try": job_try}, code_id, SecretArg(OTP))


def test_job_is_registered():
    assert worker.send_email_otp in worker.WorkerSettings.functions


async def test_job_sends_to_the_address_on_the_row(smtp, stored):
    stored[1] = code_row()
    assert await job() is True
    assert smtp.messages[0]["To"] == TO


@pytest.mark.parametrize(
    "changes",
    [
        {"used_at": datetime.now(UTC)},  # đã thay bằng mã mới / đã dùng
        {"token_hash": "x"},  # đã nhập đúng
        {"expires_at": datetime(2020, 1, 1, tzinfo=UTC)},
        {"email": None},
    ],
)
async def test_job_skips_dead_codes(smtp, stored, changes):
    stored[1] = code_row(**changes)
    assert await job() is False
    assert smtp.commands == []


async def test_job_skips_missing_row(smtp, stored):
    assert await job(code_id=99) is False


async def test_job_retries_temporary_failures_twice(smtp, stored, caplog):
    stored[1] = code_row()
    smtp.replies["MAIL"] = "421 4.7.0 later"
    for attempt in (1, 2):
        with pytest.raises(Retry):
            await job(job_try=attempt)
    assert await job(job_try=3) is False
    assert [r.levelname for r in caplog.records] == ["WARNING", "WARNING", "ERROR"]


async def test_job_does_not_retry_a_wrong_password(smtp, stored, caplog):
    stored[1] = code_row()
    smtp.replies["AUTH"] = "535 5.7.8 bad"
    assert await job() is False
    assert "SMTP_PASSWORD" in caplog.text


@pytest.mark.parametrize(
    "replies",
    [
        {},
        {"AUTH": f"535 5.7.8 {USER} {PASSWORD}"},
        {"RCPT": f"550 5.1.1 <{TO}> no such user"},
        {"DATA_END": f"451 {OTP} {TO}"},
    ],
)
async def test_logs_never_contain_code_password_or_address(smtp, stored, caplog, replies):
    stored[1] = code_row()
    smtp.replies.update(replies)
    with caplog.at_level(logging.DEBUG):
        try:
            await job(job_try=1)
        except Retry:
            logging.getLogger("arq").exception("job failed")  # như arq in traceback
    assert not leaked(caplog.text)
