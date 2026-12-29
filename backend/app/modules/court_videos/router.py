"""Xem lại video của sân: Admin, nhân viên và khách / hội viên **đã đăng nhập** (người dùng chốt
29/12). Chưa đăng nhập -> 401, kể cả link file."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from app.core.db import SessionDep
from app.core.params import path_id
from app.modules.auth.deps import AuthStateDep, get_current_customer, get_customer_any_state
from app.modules.auth.member_accounts import must_change
from app.modules.court_videos import files, service
from app.modules.court_videos.schemas import CourtVideoDay, CourtVideoList, Kind


async def signed_in(state: AuthStateDep) -> None:
    """Mọi tài khoản đang đăng nhập; còn mật khẩu được giao thì phải đổi trước (E-AUTH-25)."""
    if state.user is not None and state.admin_session is not None:
        if state.user.must_change_password:
            raise must_change()
        return
    await get_current_customer(await get_customer_any_state(state))


router = APIRouter(prefix="/court-videos", tags=["court videos"], dependencies=[Depends(signed_in)])
VideoId = path_id("video_id", files.missing)


@router.get("/days/{day}", response_model=CourtVideoDay)
async def get_day(day: date, session: SessionDep):
    """Các sân có video trong ngày và số clip từng khung 30 phút, cho cả hai loại."""
    return await service.day(session, day)


@router.get("", response_model=CourtVideoList)
async def list_videos(
    session: SessionDep,
    kind: Kind,
    court: Annotated[str, Query(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    day: Annotated[date, Query(alias="date")],
    slot: Annotated[str | None, Query(pattern=r"^([01]\d|2[0-3]):(00|30)$")] = None,
):
    """Video một sân trong ngày; ``slot`` lọc một khung 30 phút (giờ VN)."""
    return CourtVideoList(items=await service.videos(session, kind, court, day, slot))


@router.get("/{video_id}/file", include_in_schema=False)
async def get_file(video_id: VideoId, request: Request, session: SessionDep) -> Response:
    key = await service.object_key(session, video_id)
    await session.close()  # phát có thể kéo dài cả phút: trả kết nối DB trước
    if key is None:
        raise files.missing()
    return await files.stream(key, request.headers.get("range"))
