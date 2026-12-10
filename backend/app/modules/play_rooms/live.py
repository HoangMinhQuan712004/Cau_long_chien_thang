"""Tin trực tiếp "phòng vừa đổi" – thay chờ polling (xin vào / duyệt / đổi đội hình... tới ngay).

Sau mỗi lệnh ghi đã commit, API phát lên kênh Redis ``CHANNEL`` tin ``{"room_id": id}``. Tin không
mang nội dung phòng: trình duyệt nhận rồi tự tải lại phòng qua API (đúng quyền, ẩn danh theo người
xem như cũ). Id phòng không phải bí mật (danh sách phòng hôm nay ai là hội viên cũng xem được).

``GET /api/v1/member-area/rooms/live`` (websocket): chỉ hội viên đã đăng nhập (cookie
``access_token``), Origin thuộc ``ALLOWED_ORIGINS``. Server -> trình duyệt:
``{"event": "room.changed", "room_id": int}`` và ``{"event": "ping"}`` mỗi 25 giây khi im lặng.
Polling cũ vẫn chạy (thưa hơn) phòng khi mất kết nối.
"""

import asyncio
import json
import logging
import time
from typing import Any

import redis.asyncio as aioredis
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.middleware import origin_allowed
from app.modules.auth import api as auth

logger = logging.getLogger(__name__)

CHANNEL = "rooms:live"
CLOSE_UNAUTHORIZED = 4401  # FE làm mới phiên rồi nối lại
CLOSE_ORIGIN = 4403
PING_S = 25.0
WAIT_S = 1.0  # chờ tin tối đa mỗi vòng (tin tới là trả ngay, không đợi hết)

router = APIRouter(prefix="/member-area", tags=["member-area"])

_redis: aioredis.Redis | None = None


def _client() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(
            settings.REDIS_URL, socket_timeout=0.5, socket_connect_timeout=0.5
        )
    return _redis


async def publish(room_ids: set[int]) -> None:
    """Gọi **sau commit**. Redis lỗi -> chỉ log tên lỗi (thay đổi đã lưu, polling sẽ bắt kịp)."""
    for room_id in sorted(room_ids):
        try:
            await _client().publish(CHANNEL, json.dumps({"room_id": room_id}))
        except Exception as exc:  # noqa: BLE001
            logger.warning("Live rooms: publish failed (%s)", type(exc).__name__)
            return


def _parse(data: Any) -> int | None:
    try:
        room_id = json.loads(data)["room_id"]
    except (ValueError, TypeError, KeyError):
        return None
    return room_id if isinstance(room_id, int) and not isinstance(room_id, bool) else None


async def _is_member(ws: WebSocket) -> bool:
    token = ws.cookies.get(auth.ACCESS_COOKIE)
    if not token:
        return False
    async with SessionLocal() as session:
        return await auth.member_of_token(session, token) is not None


@router.websocket("/rooms/live")
async def rooms_live(ws: WebSocket) -> None:
    headers = {k.lower(): v for k, v in ws.scope.get("headers", [])}
    if not origin_allowed(headers):
        await ws.close(code=CLOSE_ORIGIN)  # trước accept: bắt tay bị từ chối (403)
        return
    allowed = await _is_member(ws)
    await ws.accept()
    if not allowed:  # sau accept để trình duyệt nhận mã 4401
        await ws.close(code=CLOSE_UNAUTHORIZED)
        return
    client = aioredis.from_url(settings.REDIS_URL)
    pubsub = client.pubsub()
    try:
        await pubsub.subscribe(CHANNEL)
        receiver = asyncio.create_task(_drain(ws))
        quiet_since = time.monotonic()
        try:
            while not receiver.done():
                msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=WAIT_S)
                if msg is None:
                    if time.monotonic() - quiet_since >= PING_S:
                        await ws.send_json({"event": "ping"})
                        quiet_since = time.monotonic()
                    continue
                room_id = _parse(msg.get("data"))
                if room_id is None:
                    continue
                await ws.send_json({"event": "room.changed", "room_id": room_id})
                quiet_since = time.monotonic()
        finally:
            receiver.cancel()
    except WebSocketDisconnect:
        pass
    except Exception as exc:  # noqa: BLE001
        logger.warning("Live rooms: connection ended (%s)", type(exc).__name__)
    finally:
        try:
            await pubsub.aclose()
            await client.aclose()
        except Exception:  # noqa: BLE001
            pass


async def _drain(ws: WebSocket) -> None:
    """Đọc (và bỏ) mọi thứ trình duyệt gửi; trả về khi trình duyệt đóng kết nối."""
    try:
        while True:
            await ws.receive_text()
    except (WebSocketDisconnect, RuntimeError):
        return
