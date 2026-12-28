from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, LargeBinary, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class SiteBanner(Base):
    """Ảnh quảng cáo ở Tổng quan hội viên (WebP 2:1 ≤ 1600×800, không metadata)."""

    __tablename__ = "site_banner"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    content_type: Mapped[str] = mapped_column(String(30))
    # deferred: đọc danh sách / sửa chữ không kéo dữ liệu ảnh
    bytes: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    etag: Mapped[str] = mapped_column(String(32))
    description: Mapped[str] = mapped_column(String(150))
    link: Mapped[str | None] = mapped_column(String(500))  # None: bấm ảnh không mở gì
    position: Mapped[int] = mapped_column(Integer)  # nhỏ trước; có thể có khoảng trống sau khi xóa
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    updated_by_label: Mapped[str | None] = mapped_column(String(100))
