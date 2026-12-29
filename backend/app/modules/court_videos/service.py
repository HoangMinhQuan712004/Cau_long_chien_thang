"""Ghi, xóa và liệt kê video của sân. Ngày và khung 30 phút theo giờ VN (``settings.tz``)."""

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.modules.booking_engine import api as booking
from app.modules.court_videos.models import CourtVideo
from app.modules.court_videos.schemas import (
    CourtVideoCourt,
    CourtVideoDay,
    CourtVideoOut,
    CourtVideoSlot,
    Kind,
)

SLOT = timedelta(minutes=30)
MAX_ITEMS = 1000  # máy đo giữ tối đa 1000 clip mỗi loại mỗi sân


@dataclass(frozen=True)
class NewVideo:
    source_ref: str
    court_code: str
    kind: Kind
    start_at: datetime
    duration_s: float
    object_key: str
    size_bytes: int
    match_ref: str | None = None
    speed_kmh: float | None = None
    impact_at: datetime | None = None


async def add(session: AsyncSession, video: NewVideo) -> None:
    """Ghi một video; đã có (tin đến lần hai) thì giữ dòng cũ. Commit."""
    await session.execute(
        insert(CourtVideo)
        .values(**asdict(video), at=video.impact_at or video.start_at)
        .on_conflict_do_nothing(index_elements=[CourtVideo.source_ref])
    )
    await session.commit()


async def remove(session: AsyncSession, court: str, refs: Sequence[str]) -> int:
    """Xóa video của ``court`` theo mã phía máy đo; trả số dòng đã xóa. Commit."""
    result = await session.execute(
        delete(CourtVideo).where(CourtVideo.court_code == court, CourtVideo.source_ref.in_(refs))
    )
    await session.commit()
    return result.rowcount


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, settings.tz)


def _local_day(at: datetime | None) -> date | None:
    return at.astimezone(settings.tz).date() if at else None


def _slot(at: datetime) -> str:
    local = at.astimezone(settings.tz)
    return f"{local.hour:02d}:{'30' if local.minute >= 30 else '00'}"


async def day(session: AsyncSession, on: date) -> CourtVideoDay:
    """Sân nào có video trong ngày, mỗi khung 30 phút bao nhiêu clip; kèm ngày cũ nhất / mới nhất
    còn video (giới hạn ô chọn ngày)."""
    first, last = (
        await session.execute(select(func.min(CourtVideo.at), func.max(CourtVideo.at)))
    ).one()
    rows = await session.execute(
        select(CourtVideo.court_code, CourtVideo.kind, CourtVideo.at)
        .where(CourtVideo.at >= _midnight(on), CourtVideo.at < _midnight(on + timedelta(days=1)))
        .order_by(CourtVideo.at)
    )
    counts: dict[str, dict[str, dict[str, int]]] = {}
    for court, kind, at in rows:
        slots = counts.setdefault(court, {"play": {}, "speed": {}})[kind]
        slots[_slot(at)] = slots.get(_slot(at), 0) + 1
    names = await booking.resource_names(session) if counts else {}
    return CourtVideoDay(
        day=on,
        first_day=_local_day(first),
        last_day=_local_day(last),
        courts=[
            CourtVideoCourt(
                court_code=court,
                court_name=names.get(court, court),
                play=[CourtVideoSlot(slot=s, count=n) for s, n in counts[court]["play"].items()],
                speed=[CourtVideoSlot(slot=s, count=n) for s, n in counts[court]["speed"].items()],
            )
            for court in sorted(counts)
        ],
    )


async def videos(
    session: AsyncSession, kind: Kind, court: str, on: date, slot: str | None
) -> list[CourtVideoOut]:
    """Video một sân trong ngày hoặc trong một khung 30 phút. Trận đấu: theo thứ tự thời gian (phát
    nối tiếp); cú đập: mới nhất trước."""
    start, end = _midnight(on), _midnight(on + timedelta(days=1))
    if slot:
        start = datetime.combine(on, time.fromisoformat(slot), settings.tz)
        end = start + SLOT
    order = CourtVideo.at.desc() if kind == "speed" else CourtVideo.at
    rows = await session.scalars(
        select(CourtVideo)
        .where(
            CourtVideo.court_code == court,
            CourtVideo.kind == kind,
            CourtVideo.at >= start,
            CourtVideo.at < end,
        )
        .order_by(order, CourtVideo.id)
        .limit(MAX_ITEMS)
    )
    return [
        CourtVideoOut(
            id=v.id,
            start_at=v.start_at,
            duration_s=v.duration_s,
            speed_kmh=v.speed_kmh,
            impact_offset_s=(v.impact_at - v.start_at).total_seconds() if v.impact_at else None,
            url=f"{settings.API_PREFIX}/court-videos/{v.id}/file",
        )
        for v in rows
    ]


async def object_key(session: AsyncSession, video_id: int) -> str | None:
    return await session.scalar(select(CourtVideo.object_key).where(CourtVideo.id == video_id))
