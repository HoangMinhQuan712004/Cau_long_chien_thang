"""Mã trong link màn hình TV ``/tv?ma=<mã>``.

Mã suy ra từ ``SECRET_KEY`` và ``TV_LINK_VERSION`` nên không lưu DB, không cần đặt biến trên máy
chủ: Admin xem link ở Quản trị > Kỷ lục. Đổi mã: tăng ``TV_LINK_VERSION`` rồi khởi động lại (đổi
``SECRET_KEY`` cũng đổi mã).
"""

import hashlib
import hmac

from app.core.config import settings

# Bỏ 0 o 1 l i: gõ mã bằng điều khiển TV không nhầm
ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"
LENGTH = 8


def code() -> str:
    label = f"tv-link:v{settings.TV_LINK_VERSION}".encode()
    number = int.from_bytes(hmac.new(settings.SECRET_KEY.encode(), label, hashlib.sha256).digest())
    chars = []
    for _ in range(LENGTH):
        number, index = divmod(number, len(ALPHABET))
        chars.append(ALPHABET[index])
    return "".join(chars)


def matches(raw: str | None) -> bool:
    return hmac.compare_digest((raw or "").strip().lower().encode(), code().encode())


def path() -> str:
    return f"/tv?ma={code()}"
