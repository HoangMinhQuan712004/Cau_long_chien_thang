"""Ký yêu cầu đọc file theo AWS Signature Version 4 (MinIO / S3), chỉ dùng thư viện chuẩn.

Đủ cho ``GET`` / ``HEAD`` một object có tên an toàn (đã kiểm trước), không có query.
"""

import hashlib
import hmac
from collections.abc import Mapping
from datetime import datetime
from urllib.parse import urlsplit

EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
REGION = "us-east-1"


def _hmac(key: bytes, text: str) -> bytes:
    return hmac.new(key, text.encode(), hashlib.sha256).digest()


def signed_headers(
    method: str,
    url: str,
    *,
    access_key: str,
    secret_key: str,
    now: datetime,
    extra: Mapping[str, str] | None = None,
    payload_hash: str = EMPTY_SHA256,
) -> dict[str, str]:
    """Header gửi kèm yêu cầu, gồm ``extra`` (cũng được ký) và ``Authorization``. ``now``: UTC."""
    parts = urlsplit(url)
    stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    headers = {
        "Host": parts.netloc,
        **(extra or {}),
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": stamp,
    }
    lower = {k.lower(): v.strip() for k, v in headers.items()}
    names = ";".join(sorted(lower))
    lines = "".join(f"{k}:{lower[k]}\n" for k in sorted(lower))
    canonical = f"{method}\n{parts.path}\n\n{lines}\n{names}\n{payload_hash}"
    scope = f"{day}/{REGION}/s3/aws4_request"
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    key = f"AWS4{secret_key}".encode()
    for part in (day, REGION, "s3", "aws4_request"):
        key = _hmac(key, part)
    signature = _hmac(key, f"AWS4-HMAC-SHA256\n{stamp}\n{scope}\n{digest}").hex()
    headers["Authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
        f"SignedHeaders={names}, Signature={signature}"
    )
    return headers
