"""Màn hình TV ``/tv`` ở sân: Bảng xếp hạng + chúc mừng kỷ lục mới, **không đăng nhập**, khóa bằng
mã trong link (``?ma=``, xem ``tv_link``) ở mọi cửa: bảng, dòng kỷ lục, ảnh, websocket. Sai mã ->
403 ``E-TV-1``.

Người xem luôn là khách lạ (``viewer_id`` None): ẩn danh như T-030, ``is_me`` luôn false kể cả khi
trình duyệt có cookie hội viên; không trả SĐT, mã hội viên hay ``customer_id`` (ảnh đại diện gọi
theo id số đo).

Websocket ``/tv/records/live``: cùng tin với bản hội viên (``records.live``), kiểm Origin, không
đọc cookie. Vì không đăng nhập nên mỗi tiến trình chỉ nhận ``TV_LIVE_MAX_CONNECTIONS`` kết nối cùng
lúc, ``TV_LIVE_MAX_PER_IP`` của mỗi IP, và đóng kết nối nào gửi tin lên; quá trần thì từ chối, TV
vẫn chạy bằng lần hỏi bảng định kỳ.
"""

import datetime as dt
from collections import Counter
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, WebSocket
from fastapi.responses import Response

from app.core import images
from app.core.config import settings
from app.core.context import client_ip, resolve_client_ip
from app.core.db import SessionDep
from app.core.errors import AppError
from app.core.params import not_found, path_id
from app.core.ratelimit import failures_exceeded, rate_limit, record_failure
from app.modules.members import api as members
from app.modules.records import live, service, tv_link
from app.modules.records.router import BREAK_NOT_FOUND, PeriodDay, no_store
from app.modules.records.schemas import LiveRecordBreak, Period, SpeedRanking

# Mỗi TV hỏi bảng 2 lần / phút + mỗi tin trực tiếp, mỗi lần đổi kỳ; mọi TV ở sân ra chung một IP
LIST_PER_MINUTE = 60
# Một bảng tối đa 10 ảnh, đổi kỳ thì tải thêm; trình duyệt giữ 1 giờ
AVATAR_PER_MINUTE = 120
AVATAR_CACHE = "private, max-age=3600"
GUESS_LIMIT = 20  # số lần sai mã của một IP trong GUESS_WINDOW_S
GUESS_WINDOW_S = 600
CLOSE_BAD_CODE = 4403
CLOSE_FULL = 1013  # quá trần: thử lại sau
CLOSE_TALKING = 1008  # TV chỉ nghe; client gửi tin là không phải TV

router = APIRouter(prefix="/tv", tags=["tv"])

BAD_CODE_MESSAGE = "Link màn hình TV không đúng. Lấy link ở Quản trị → Kỷ lục."


async def _code_error(code: str | None, ip: str | None) -> AppError | None:
    """Mã đúng luôn qua, kể cả khi IP đang bị chặn vì đoán sai: TV và khách chung Wi-Fi của sân,
    người lạ đoán bừa không được làm TV tắt. Sai quá ``GUESS_LIMIT`` lần -> 429."""
    if tv_link.matches(code):
        return None
    key = ip or "unknown"
    retry_after = await failures_exceeded("tv.code", key, GUESS_LIMIT, GUESS_WINDOW_S)
    if retry_after is not None:
        headers = {"Retry-After": str(retry_after)}
        return AppError("E-TV-1", BAD_CODE_MESSAGE, 429, headers=headers)
    if code:  # mở link thiếu mã không phải đoán
        await record_failure("tv.code", key, GUESS_WINDOW_S)
    return AppError("E-TV-1", BAD_CODE_MESSAGE, 403)


async def require_code(
    ma: Annotated[str | None, Query(description="Mã trong link màn hình TV")] = None,
) -> None:
    if error := await _code_error(ma, client_ip()):
        raise error


def guarded(scope: str, limit: int) -> list:
    """Kiểm mã **trước** khi tính lượt: đoán sai không ăn vào lượt của TV cùng IP."""
    return [Depends(require_code), Depends(rate_limit(scope, limit))]


@router.get(
    "/ranking",
    response_model=SpeedRanking,
    dependencies=[Depends(no_store), *guarded("tv.ranking", LIST_PER_MINUTE)],
)
async def tv_ranking(
    session: SessionDep,
    period: Annotated[Period, Query()] = "month",
    day: PeriodDay = None,
):
    """Bảng xếp hạng của màn hình TV (không đăng nhập): cùng dữ liệu ``/member-area/speed-ranking``
    như một khách lạ nhìn – ``me`` luôn null, ``is_me`` false, người tắt "Hiện trên kỷ lục" luôn ẩn
    danh, ảnh gọi theo id số đo."""
    today = dt.datetime.now(settings.tz).date()
    return await service.ranking(session, None, period, day or today)


@router.get(
    "/record-breaks/{record_id}",
    response_model=LiveRecordBreak,
    responses={404: {}},
    dependencies=[Depends(no_store), *guarded("tv.break", LIST_PER_MINUTE)],
)
async def tv_record_break(
    record_id: path_id("record_id", BREAK_NOT_FOUND),  # T-070
    session: SessionDep,
):
    """Dòng của một cú **vừa đo** (24 giờ) ở kỳ rộng nhất mà nó phá kỷ lục, cho màn chúc mừng;
    cú cũ hơn hoặc không phá kỷ lục kỳ nào -> 404."""
    found = await service.tv_record_break(session, record_id, dt.datetime.now(dt.UTC))
    if found is None:
        raise BREAK_NOT_FOUND()
    return found


@router.get(
    "/records/{record_id}/avatar",
    response_class=Response,
    responses={200: {"content": {"image/webp": {}}}, 304: {}, 404: {}},
    dependencies=guarded("tv.avatar", AVATAR_PER_MINUTE),
)
async def tv_avatar(
    record_id: path_id("record_id", not_found("Không tìm thấy ảnh.")),  # T-070
    session: SessionDep,
    if_none_match: Annotated[str | None, Header()] = None,
    v: str | None = None,
):
    """Ảnh đại diện của người có số đo lên được TV (một dòng Bảng xếp hạng của kỳ nào đó, hoặc vừa
    đo trong 24 giờ); số đo khác, người đang ẩn danh, chưa có ảnh -> 404.
    ``v`` = etag để phá cache."""
    owner = await service.tv_avatar_owner(session, record_id, dt.datetime.now(dt.UTC))
    stored = await members.load_avatar(session, owner) if owner is not None else None
    return images.image_response(stored, if_none_match, AVATAR_CACHE)


_open = 0  # số websocket đang mở của tiến trình này
_open_by_ip: Counter[str] = Counter()  # trong đó của từng IP; về 0 thì bỏ khóa


def _full(ip: str | None) -> bool:
    """Không biết IP thì chỉ tính trần chung."""
    return _open >= settings.TV_LIVE_MAX_CONNECTIONS or (
        ip is not None and _open_by_ip[ip] >= settings.TV_LIVE_MAX_PER_IP
    )


async def _hang_up_on_talk(ws: WebSocket) -> None:
    """TV chỉ nghe: đóng ngay khi client gửi bất cứ tin gì (chữ hay nhị phân)."""
    if (await ws.receive())["type"] == "websocket.receive":
        await ws.close(code=CLOSE_TALKING)


@router.websocket("/records/live")
async def tv_records_live(ws: WebSocket) -> None:
    global _open
    if await live.refuse_foreign_origin(ws):
        return
    ip = resolve_client_ip(ws.scope)  # ``client_ip()`` chỉ có trong request http
    if await _code_error(ws.query_params.get("ma"), ip):
        await ws.close(code=CLOSE_BAD_CODE)
        return
    if _full(ip):
        await ws.close(code=CLOSE_FULL)  # trước accept: bắt tay bị từ chối (403)
        return
    _open += 1
    if ip is not None:
        _open_by_ip[ip] += 1
    try:
        await ws.accept()
        await live.relay(ws, None, _hang_up_on_talk)
    finally:
        _open -= 1
        if ip is not None:
            _open_by_ip[ip] -= 1
            if _open_by_ip[ip] <= 0:
                del _open_by_ip[ip]
