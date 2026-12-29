"""Chuyển tiếp file video từ bucket riêng của máy đo (stream, có Range để tua).

Bucket không cho đọc ẩn danh: yêu cầu được ký bằng tài khoản MinIO **chỉ đọc**. Trình duyệt chỉ
thấy đường dẫn của web và phải đăng nhập.
"""

import logging
from datetime import UTC, datetime

import httpx
from fastapi.responses import Response, StreamingResponse
from starlette.background import BackgroundTask

from app.core.config import settings
from app.core.errors import AppError
from app.modules.court_videos import sigv4

logger = logging.getLogger(__name__)

PASSED = ("content-type", "content-length", "content-range", "accept-ranges", "etag")
TIMEOUT = httpx.Timeout(10.0, read=30.0)
TRANSPORT: httpx.AsyncBaseTransport | None = None  # test thay bằng MinIO giả


def missing() -> AppError:
    return AppError("E-VID-1", "Không tìm thấy video.", 404)


async def stream(key: str, byte_range: str | None) -> Response:
    if not settings.COURT_VIDEOS_ORIGIN:
        raise missing()
    url = f"{settings.COURT_VIDEOS_ORIGIN.rstrip('/')}/{settings.COURT_VIDEOS_BUCKET}/{key}"
    headers = sigv4.signed_headers(
        "GET",
        url,
        access_key=settings.COURT_VIDEOS_ACCESS_KEY,
        secret_key=settings.COURT_VIDEOS_SECRET_KEY,
        now=datetime.now(UTC),
        # identity: byte nguyên văn nên Content-Length / Range khớp
        extra={"Accept-Encoding": "identity"} | ({"Range": byte_range[:100]} if byte_range else {}),
    )
    client = httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False, transport=TRANSPORT)
    try:
        upstream = await client.send(client.build_request("GET", url, headers=headers), stream=True)
    except httpx.HTTPError as exc:
        await client.aclose()
        logger.warning("Court videos: store unreachable (%s)", type(exc).__name__)
        raise _unavailable() from None

    async def close() -> None:
        await upstream.aclose()
        await client.aclose()

    if upstream.status_code not in (200, 206):
        await close()
        if upstream.status_code == 416:
            return Response(status_code=416)
        if upstream.status_code == 404:  # máy đo vừa xóa clip cũ, tin báo chưa tới
            raise missing()
        logger.warning("Court videos: store answered %s", upstream.status_code)
        raise _unavailable()
    out = {k: v for k, v in upstream.headers.items() if k.lower() in PASSED}
    out["Cache-Control"] = "private, max-age=86400"
    return StreamingResponse(
        upstream.aiter_bytes(),
        status_code=upstream.status_code,
        headers=out,
        background=BackgroundTask(close),
    )


def _unavailable() -> AppError:
    return AppError("E-VID-2", "Chưa phát được video, thử lại sau.", 502)
