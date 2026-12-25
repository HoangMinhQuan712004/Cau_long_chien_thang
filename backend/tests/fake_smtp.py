"""Máy chủ SMTP giả trên 127.0.0.1 (STARTTLS hoặc TLS ngay từ đầu) – test không gửi ra mạng.

``replies`` đổi câu trả lời theo lệnh, vd ``{"AUTH": "535 5.7.8 sai"}``; ``DATA_END`` là câu trả lời
sau khi nhận xong nội dung thư.
"""

import base64
import datetime as dt
import ipaddress
import socketserver
import ssl
import threading
from email import message_from_bytes, policy
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


def make_cert(folder: Path, ip: str = "127.0.0.1") -> Path:
    """Chứng chỉ tự ký cho địa chỉ ``ip`` (khóa + chứng chỉ chung một tệp PEM)."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "fake smtp")])
    now = dt.datetime.now(dt.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=3650))  # bộ test có thể chạy ở giờ giả
        .not_valid_after(now + dt.timedelta(days=3650))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(ip))]), critical=False
        )
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(
            x509.KeyUsage(True, False, False, False, False, True, True, False, False),
            critical=True,
        )
        .sign(key, hashes.SHA256())
    )
    path = folder / f"smtp-{ip}.pem"
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        + cert.public_bytes(serialization.Encoding.PEM)
    )
    return path


class _Handler(socketserver.StreamRequestHandler):
    server: "FakeSmtp"

    def setup(self) -> None:
        if self.server.implicit_tls:
            self.request = self.server.tls.wrap_socket(self.request, server_side=True)
        super().setup()

    def _say(self, line: str) -> None:
        self.wfile.write(line.encode() + b"\r\n")

    def handle(self) -> None:
        server = self.server
        secure = server.implicit_tls
        self._say("220 fake")
        while line := self.rfile.readline():
            text = line.decode().rstrip("\r\n")
            verb = text.split(" ", 1)[0].upper()
            server.commands.append((verb, secure))
            if verb in server.replies:
                reply = server.replies[verb]
                if reply is None:  # rớt kết nối giữa chừng
                    return
                self._say(reply)
            elif verb == "EHLO":
                lines = ["fake", "8BITMIME", "SMTPUTF8", "AUTH PLAIN"]
                if server.starttls and not secure:
                    lines.append("STARTTLS")
                for item in lines[:-1]:
                    self._say(f"250-{item}")
                self._say(f"250 {lines[-1]}")
            elif verb == "STARTTLS":
                self._say("220 go")
                self.request = server.tls.wrap_socket(self.request, server_side=True)
                self.rfile = self.request.makefile("rb")
                self.wfile = self.request.makefile("wb", buffering=0)
                secure = True
            elif verb == "AUTH":
                _, user, password = base64.b64decode(text.split()[2]).decode().split("\0")
                server.logins.append((user, password))
                self._say("235 ok")
            elif verb == "DATA":
                self._say("354 go")
                body = b""
                while (part := self.rfile.readline()) not in (b".\r\n", b""):
                    body += part
                server.messages.append(message_from_bytes(body, policy=policy.default))
                self._say(server.replies.get("DATA_END") or "250 queued")
            elif verb == "QUIT":
                self._say("221 bye")
                return
            else:
                self._say("250 ok")


class FakeSmtp(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, cert: Path, *, implicit_tls: bool = False, starttls: bool = True) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.load_cert_chain(cert)
        self.implicit_tls = implicit_tls
        self.starttls = starttls
        self.replies: dict[str, str | None] = {}
        self.commands: list[tuple[str, bool]] = []  # (lệnh, đã mã hóa chưa)
        self.logins: list[tuple[str, str]] = []
        self.messages: list = []

    @property
    def port(self) -> int:
        return self.server_address[1]

    def handle_error(self, request, client_address) -> None:
        """Client bỏ giữa chừng (chứng chỉ không tin cậy) – không in ra stderr."""

    def __enter__(self):
        threading.Thread(target=self.serve_forever, args=(0.05,), daemon=True).start()
        return self

    def __exit__(self, *args) -> None:
        self.shutdown()
        self.server_close()
