"""Ngăn chi tiết sân (/admin/san): chi tiết + thống kê theo kỳ – router phụ gắn vào ``router``."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.db import SessionDep
from app.core.permissions import Perm, Principal, require
from app.modules.booking_engine import resource_detail
from app.modules.booking_engine.resource_detail import (
    SLOTS_PAGE_MAX,
    Period,
    ResourceDetailOut,
    ResourceSlotsOut,
    ResourceStatsOut,
    SlotFilter,
    SlotWhen,
)
from app.modules.booking_engine.tenant import current_tenant_id

router = APIRouter()
ConfigManager = Annotated[Principal, Depends(require(Perm.BOOKING_CONFIG_MANAGE))]


@router.get("/resources/{code}/detail", response_model=ResourceDetailOut)
async def resource_detail_view(code: str, _: ConfigManager, session: SessionDep):
    """Thông tin sân + giá của loại sân (chỉ xem) + tối đa 20 booking / sự kiện sắp tới."""
    return await resource_detail.resource_detail(session, current_tenant_id(), code)


@router.get("/resources/{code}/stats", response_model=ResourceStatsOut)
async def resource_stats(
    code: str,
    _: ConfigManager,
    session: SessionDep,
    period: Period = "month",
    day: Annotated[date | None, Query(alias="date")] = None,
):
    """Thống kê sân theo tuần / tháng / năm chứa ``date`` (mặc định hôm nay), tính tới hôm nay;
    kèm kỳ trước cùng số ngày. Cách tính như màn Báo cáo."""
    return await resource_detail.resource_stats(session, current_tenant_id(), code, period, day)


@router.get("/resources/{code}/slots", response_model=ResourceSlotsOut)
async def resource_slots(
    code: str,
    _: ConfigManager,
    session: SessionDep,
    when: SlotWhen = "past",
    q: Annotated[
        str | None,
        Query(max_length=60, description="Mã booking / sự kiện, tên khách / sự kiện, SĐT (chữ số)"),
    ] = None,
    status: Annotated[
        SlotFilter | None, Query(description="Trạng thái tiền của booking; session = chỉ sự kiện")
    ] = None,
    date_from: Annotated[date | None, Query(description="Ngày chơi từ (giờ VN)")] = None,
    date_to: Annotated[date | None, Query(description="Ngày chơi đến, tính cả ngày này")] = None,
    limit: Annotated[int, Query(ge=1, le=SLOTS_PAGE_MAX)] = 20,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
):
    """Lịch của sân có tìm / lọc / phân trang cho ngăn chi tiết sân: sắp tới (sớm nhất trước) hoặc
    đã qua (mới nhất trước). Không trả SĐT. 404 sân không có."""
    return await resource_detail.resource_slots(
        session,
        current_tenant_id(),
        code,
        when=when,
        q=q,
        status=status,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
