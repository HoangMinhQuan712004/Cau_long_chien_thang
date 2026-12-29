"""Video của sân do máy đo ShuttleTrack quay: từng phút trận đấu và từng cú đập nhanh.

Chỉ giữ thông tin (sân, giờ, file nào trên MinIO); file nằm ở bucket riêng của máy đo. Máy đo xóa
clip cũ thì báo ``video.removed`` và dòng ở đây xóa theo.
"""

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Float, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

KINDS = ("play", "speed")


class CourtVideo(Base):
    __tablename__ = "court_video"
    __table_args__ = (
        CheckConstraint("kind IN ('play', 'speed')", name="kind"),
        CheckConstraint(
            "kind <> 'speed' OR (speed_kmh IS NOT NULL AND impact_at IS NOT NULL)", name="speed"
        ),
        Index("ix_court_video_at", "at"),
        Index("ix_court_video_court_code_kind_at", "court_code", "kind", "at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    # ``video_id`` phía máy đo (chống ghi trùng khi tin đến hai lần)
    source_ref: Mapped[str] = mapped_column(String(128), unique=True)
    court_code: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(10))
    # Mốc xếp ngày / khung giờ: trận đấu = lúc bắt đầu clip, cú đập = lúc đập
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_s: Mapped[float] = mapped_column(Float)
    object_key: Mapped[str] = mapped_column(String(300))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    match_ref: Mapped[str | None] = mapped_column(String(96))
    speed_kmh: Mapped[float | None] = mapped_column(Float)
    impact_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
