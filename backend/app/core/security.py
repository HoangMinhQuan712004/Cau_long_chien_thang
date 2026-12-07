import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Literal, NamedTuple

import jwt
from pwdlib import PasswordHash

from app.core.config import settings

ALGORITHM = "HS256"
TokenType = Literal["access", "refresh"]

password_hash = PasswordHash.recommended()

# Băm Argon2 tốn CPU (~50 ms) và 64 MB RAM mỗi lần: một luồng riêng cho mỗi tiến trình, để nhiều
# người đăng nhập cùng lúc không làm đứng các request khác và không ngốn hết RAM.
_hashing = ThreadPoolExecutor(max_workers=1, thread_name_prefix="argon2")


async def in_hashing_thread[T](fn: Callable[..., T], *args: str) -> T:
    """``await in_hashing_thread(verify_password, mật_khẩu, hash)`` – không chặn event loop."""
    return await asyncio.get_running_loop().run_in_executor(_hashing, fn, *args)


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return password_hash.verify(password, hashed)


def create_token(subject: str, token_type: TokenType, version: int = 0) -> str:
    """JWT khách; ``version`` = ``User.token_version`` lúc cấp (claim ``ver``)."""
    if token_type == "access":
        expires = timedelta(minutes=settings.ACCESS_TOKEN_MINUTES)
    else:
        expires = timedelta(days=settings.REFRESH_TOKEN_DAYS)
    now = datetime.now(UTC)
    payload = {
        "sub": subject,
        "type": token_type,
        "ver": version,
        "iat": now,
        "exp": now + expires,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=ALGORITHM)


class TokenClaims(NamedTuple):
    subject: str
    version: int


def decode_token(token: str, token_type: TokenType) -> TokenClaims | None:
    """JWT đúng loại -> (user id, ver; thiếu ver = 0); sai -> None."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None
    subject, version = payload.get("sub"), payload.get("ver", 0)
    if (
        payload.get("type") != token_type
        or not isinstance(subject, str)
        or not subject.isdecimal()
        or type(version) is not int
    ):
        return None
    return TokenClaims(subject, version)
