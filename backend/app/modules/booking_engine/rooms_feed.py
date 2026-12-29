"""Nguồn dữ liệu cho phòng chơi (T-017) – chỉ đọc.

Phòng chơi (module ``play_rooms``) không query bảng ``booking``: lấy khối booking qua hàm này.
``customer_ref`` chỉ trả qua hàm (không đi vào payload sự kiện – có thể là ``phone:…``).
"""

import datetime as dt

from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.booking_engine.dto import RoomSource
from app.modules.booking_engine.models import Booking, BookingOrder, Resource, ResourceType


def _query(tenant_id: int) -> Select:
    return (
        select(
            Booking.code,
            Booking.customer_ref,
            Resource.code,
            Resource.name,
            ResourceType.name,
            Booking.start_at,
            Booking.end_at,
            BookingOrder.min_tier,
            BookingOrder.max_tier,
            Booking.customer_name,
        )
        .join(BookingOrder, BookingOrder.id == Booking.order_id)
        .join(Resource, Resource.id == Booking.resource_id)
        .join(ResourceType, ResourceType.id == Resource.resource_type_id)
        .where(Booking.tenant_id == tenant_id, Booking.payment_status != "cancelled")
        .order_by(Booking.start_at, Booking.code)
    )


def _row(r) -> RoomSource:
    return RoomSource(
        code=r[0],
        customer_ref=r[1],
        resource_code=r[2],
        resource_name=r[3],
        resource_type_name=r[4],
        start_at=r[5],
        end_at=r[6],
        min_tier=r[7],
        max_tier=r[8],
        customer_name=r[9],
    )


async def by_codes(session: AsyncSession, tenant_id: int, codes: list[str]) -> list[RoomSource]:
    if not codes:
        return []
    rows = await session.execute(_query(tenant_id).where(Booking.code.in_(sorted(set(codes)))))
    return [_row(r) for r in rows]


async def cancelled_codes(session: AsyncSession, tenant_id: int, codes: list[str]) -> set[str]:
    """Mã nào đã bị hủy (T-051) – phòng ẩn ngay trong transaction hủy, không chờ worker."""
    if not codes:
        return set()
    return set(
        await session.scalars(
            select(Booking.code).where(
                Booking.tenant_id == tenant_id,
                Booking.code.in_(sorted(set(codes))),
                Booking.payment_status == "cancelled",
            )
        )
    )


async def cancelled_before_end_codes(
    session: AsyncSession, tenant_id: int, codes: list[str]
) -> set[str]:
    """Mã nào bị hủy **trước** giờ kết thúc: phòng dừng ngay. Hủy từ giờ kết thúc trở đi chỉ là trừ
    tiền, buổi đã chơi thật nên phòng không đổi (T-052)."""
    if not codes:
        return set()
    return set(
        await session.scalars(
            select(Booking.code).where(
                Booking.tenant_id == tenant_id,
                Booking.code.in_(sorted(set(codes))),
                Booking.payment_status == "cancelled",
                Booking.cancelled_at < Booking.end_at,
            )
        )
    )


async def codes_owned_by(
    session: AsyncSession, tenant_id: int, codes: list[str], refs: list[str]
) -> set[str]:
    """Mã booking nào thuộc khách có các ``refs`` – chủ đơn là Host đầu tiên của phòng (T-054)."""
    if not codes or not refs:
        return set()
    return set(
        await session.scalars(
            select(Booking.code).where(
                Booking.tenant_id == tenant_id,
                Booking.code.in_(sorted(set(codes))),
                Booking.customer_ref.in_(sorted(set(refs))),
            )
        )
    )


async def without_profile_on(
    session: AsyncSession, tenant_id: int, day: dt.date, after: dt.datetime
) -> list[RoomSource]:
    """Khối đặt online lúc khách chưa có hồ sơ (``phone:…``), chơi ngày ``day``, chưa kết thúc tại
    ``after``."""
    rows = await session.execute(
        _query(tenant_id).where(
            Booking.play_date == day,
            Booking.customer_ref.startswith("phone:"),
            Booking.end_at > after,
        )
    )
    return [_row(r) for r in rows]


async def ending_after(
    session: AsyncSession, tenant_id: int, after: dt.datetime, play_dates: list[dt.date]
) -> list[RoomSource]:
    """Khối booking còn chưa kết thúc tại ``after``: các ngày ``play_dates``, và **mọi ngày sau đó**
    với lượt đặt online lúc khách chưa có hồ sơ (``phone:…``) – khách đăng ký lúc nào cũng được."""
    rows = await session.execute(
        _query(tenant_id).where(
            Booking.play_date >= min(play_dates),
            or_(Booking.play_date.in_(play_dates), Booking.customer_ref.startswith("phone:")),
            Booking.end_at > after,
        )
    )
    return [_row(r) for r in rows]
