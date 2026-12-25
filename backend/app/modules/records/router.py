"""Bảng xếp hạng tốc độ cú đập của khu hội viên (T-030 giai đoạn A) – chỉ đọc.

T-047: hội viên gửi cú đập của mình (chờ Admin duyệt), xem / rút lại bản đã gửi.
"""

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.core.config import settings
from app.core.db import SessionDep
from app.core.idempotency import IdempotencyDep
from app.core.middleware import require_origin
from app.core.params import not_found, path_id
from app.modules.auth import api as auth
from app.modules.records import manual, service
from app.modules.records.schemas import (
    LiveRecordBreak,
    MySpeedRecord,
    MySpeedRecordList,
    Period,
    RecordBreakList,
    RecordVideoList,
    SpeedRanking,
    SpeedSubmitIn,
    VideoPeriod,
)

router = APIRouter(prefix="/member-area", tags=["member-area"])

# Ngày bất kỳ trong kỳ muốn xem; chặn xa để phép cộng ngày không tràn
PeriodDay = Annotated[
    dt.date | None,
    Query(
        alias="date",
        ge=dt.date(2000, 1, 1),
        le=dt.date(2100, 12, 31),
        description="Ngày bất kỳ trong kỳ, mặc định hôm nay",
    ),
]


BREAK_NOT_FOUND = not_found("Không tìm thấy lần phá kỷ lục.")


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


@router.get("/speed-ranking", response_model=SpeedRanking, dependencies=[Depends(no_store)])
async def speed_ranking(
    member: auth.CurrentMember,
    session: SessionDep,
    period: Annotated[Period, Query()] = "month",
    day: Annotated[
        dt.date | None, Query(alias="date", description="Ngày bất kỳ trong kỳ, mặc định hôm nay")
    ] = None,
):
    """Top 10 cú đập nhanh nhất trong kỳ (tuần T2→CN / tháng / năm, giờ VN) + hạng của tôi.

    Xếp theo từng cú (T-053): một người chiếm được nhiều bậc; bằng km/h thì cú đạt trước xếp trên.
    Hạng của tôi là hạng cú tốt nhất của mình. Chỉ hội viên Hoạt động có tài khoản liên kết. Tắt
    "Hiện trên kỷ lục" -> "Hội viên ẩn danh" (mình luôn thấy tên mình). Không trả id của người
    khác. ``period`` / ``date`` sai -> 422.

    T-049: ``video`` là video của đúng cú đó (ẩn danh vẫn phát).
    """
    today = dt.datetime.now(settings.tz).date()
    return await service.ranking(session, member.customer_id, period, day or today)


@router.get("/record-videos", response_model=RecordVideoList, dependencies=[Depends(no_store)])
async def record_videos(
    member: auth.CurrentMember,
    session: SessionDep,
    period: Annotated[VideoPeriod, Query()] = "month",
    day: Annotated[
        dt.date | None, Query(alias="date", description="Ngày bất kỳ trong kỳ, mặc định hôm nay")
    ] = None,
):
    """Video & kỷ lục (T-046): số đo có video trong kỳ (tuần T2→CN / tháng / năm / mọi thời gian,
    giờ VN), mới nhất trước, tối đa 60. Ẩn danh như Bảng xếp hạng (video vẫn phát)."""
    today = dt.datetime.now(settings.tz).date()
    return await service.record_videos(session, member.customer_id, period, day or today)


@router.get("/record-breaks", response_model=RecordBreakList, dependencies=[Depends(no_store)])
async def record_breaks(
    member: auth.CurrentMember,
    session: SessionDep,
    period: Annotated[VideoPeriod, Query()] = "all",
    day: PeriodDay = None,
):
    """Các lần phá kỷ lục toàn cụm (T-048), mới nhất trước, gồm cả lần chưa có video.

    Kỳ tuần T2→CN / tháng / năm (giờ VN) chứa ``date`` là một chuỗi **riêng**: đầu kỳ tính lại, lần
    đầu là mốc đầu, ``delta_kmh``, ``previous_kmh``, ``held_days``, ``is_current`` đều trong kỳ. Ẩn
    danh như Bảng xếp hạng (video vẫn phát). ``period`` / ``date`` sai -> 422.
    """
    today = dt.datetime.now(settings.tz).date()
    return await service.record_breaks(session, member.customer_id, period, today, day)


@router.get(
    "/record-breaks/{record_id}",
    response_model=LiveRecordBreak,
    responses={404: {}},
    dependencies=[Depends(no_store)],
)
async def record_break(
    record_id: path_id("record_id", BREAK_NOT_FOUND),  # T-070
    member: auth.CurrentMember,
    session: SessionDep,
):
    """Dòng của **một cú** ở kỳ rộng nhất mà nó phá kỷ lục (mọi thời gian, năm, tháng, tuần) – cột
    thông tin của màn "Kỷ lục mới". Cú không phá kỷ lục kỳ nào -> 404."""
    today = dt.datetime.now(settings.tz).date()
    found = await service.record_break(session, member.customer_id, record_id, today)
    if found is None:
        raise BREAK_NOT_FOUND()
    return found


# ------------------------------------------------------------------ hội viên gửi cú đập (T-047)

WRITE = [Depends(require_origin), Depends(no_store)]


def _me(member: auth.LinkedMember) -> manual.Submitter:
    return manual.Submitter(user_id=member.user_id, customer_id=member.customer_id)


@router.post("/speed-records", response_model=MySpeedRecord, status_code=201, dependencies=WRITE)
async def submit_speed_record(
    data: SpeedSubmitIn, member: auth.CurrentMember, idem: IdempotencyDep, session: SessionDep
):
    """Gửi cú đập của **chính mình** (km/h, thời điểm, sân, link video) -> "Chờ duyệt"; chưa tính
    hạng / kỷ lục tới khi Admin duyệt. Audit ``record.submit``.
    403 E-REC-7 (hội viên Ngừng) · 422 E-REC-5 / E-REC-6 / E-REC-1 · 429 E-SEC-5 (đã gửi 5 bản
    trong ngày giờ VN – mọi trạng thái, bản đã rút lại không tính; lượt lỗi không tính).
    """
    me = _me(member)
    return await idem.run(
        session, f"customer:{me.user_id}", lambda: manual.submit(session, me, data), 201
    )


@router.get(
    "/speed-records/mine", response_model=MySpeedRecordList, dependencies=[Depends(no_store)]
)
async def my_speed_records(member: auth.CurrentMember, session: SessionDep):
    """Bản tôi đã gửi (Chờ duyệt / Đã duyệt / Bị từ chối + lý do), mới gửi trước; kèm danh sách
    sân đang hoạt động cho hộp "Gửi cú đập". Không có bản của người khác."""
    return await manual.list_mine(session, member.customer_id)


@router.delete("/speed-records/{record_id}", status_code=204, dependencies=WRITE)
async def withdraw_speed_record(
    record_id: path_id("record_id", not_found("Không tìm thấy số đo.")),  # T-070
    member: auth.CurrentMember,
    idem: IdempotencyDep,
    session: SessionDep,
):
    """Rút lại bản **chờ duyệt** của mình (xóa). Không phải của mình -> 404 · đã duyệt / bị từ
    chối -> 409 E-REC-4."""
    me = _me(member)
    return await idem.run(
        session, f"customer:{me.user_id}", lambda: manual.withdraw(session, me, record_id), 204
    )
