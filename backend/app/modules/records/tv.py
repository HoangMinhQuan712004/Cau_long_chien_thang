"""Màn hình TV ``/tv`` ở sân: chiếu video phá kỷ lục, **công khai, không đăng nhập**.

Người xem luôn là khách lạ (``viewer_id`` None): ẩn danh như T-030, ``is_me`` luôn false kể cả khi
trình duyệt có cookie hội viên; không trả SĐT, mã hội viên hay ``customer_id`` (ảnh đại diện gọi
theo id số đo).

Websocket ``/tv/records/live``: cùng tin với bản hội viên (``records.live``), kiểm Origin, không
đọc cookie. Vì công khai nên mỗi tiến trình chỉ nhận ``TV_LIVE_MAX_CONNECTIONS`` kết nối cùng lúc;
quá trần thì từ chối, TV vẫn chạy bằng lần hỏi danh sách định kỳ.
"""

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Depends, Header, WebSocket
from fastapi.responses import Response

from app.core import images
from app.core.config import settings
from app.core.db import SessionDep
from app.core.params import not_found, path_id
from app.core.ratelimit import rate_limit
from app.modules.members import api as members
from app.modules.records import live, service
from app.modules.records.router import no_store
from app.modules.records.schemas import TvRecordList

# Mỗi TV hỏi 2 lần / phút + mỗi tin trực tiếp một lần; mọi TV ở sân ra chung một IP
LIST_PER_MINUTE = 60
CLOSE_FULL = 1013  # quá trần: thử lại sau

router = APIRouter(prefix="/tv", tags=["tv"])


@router.get(
    "/records",
    response_model=TvRecordList,
    dependencies=[Depends(no_store), Depends(rate_limit("tv.records", LIST_PER_MINUTE))],
)
async def tv_records(session: SessionDep):
    """Các lần phá kỷ lục **có video**, mới nhất trước, tối đa 20 (công khai, cho màn hình TV).

    ``delta_kmh``, ``previous_kmh``, ``held_days`` tính trên toàn chuỗi như
    ``/member-area/record-breaks``. Người tắt "Hiện trên kỷ lục" luôn ẩn danh.
    """
    today = dt.datetime.now(settings.tz).date()
    return await service.tv_records(session, today)


@router.get(
    "/records/{record_id}/avatar",
    response_class=Response,
    responses={200: {"content": {"image/webp": {}}}, 304: {}, 404: {}},
)
async def tv_avatar(
    record_id: path_id("record_id", not_found("Không tìm thấy ảnh.")),  # T-070
    session: SessionDep,
    if_none_match: Annotated[str | None, Header()] = None,
    v: str | None = None,
):
    """Ảnh đại diện của người có số đo này; người đang ẩn danh / chưa có ảnh -> 404. ``v`` = etag
    để phá cache."""
    owner = await service.tv_avatar_owner(session, record_id)
    stored = await members.load_avatar(session, owner) if owner is not None else None
    return images.image_response(stored, if_none_match, images.CACHE_IMMUTABLE)


_open = 0  # số websocket đang mở của tiến trình này


@router.websocket("/records/live")
async def tv_records_live(ws: WebSocket) -> None:
    global _open
    if await live.refuse_foreign_origin(ws):
        return
    if _open >= settings.TV_LIVE_MAX_CONNECTIONS:
        await ws.close(code=CLOSE_FULL)  # trước accept: bắt tay bị từ chối (403)
        return
    _open += 1
    try:
        await ws.accept()
        await live.relay(ws, None)
    finally:
        _open -= 1
