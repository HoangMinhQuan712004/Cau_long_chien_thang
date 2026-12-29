"""Xem lại video của sân: bảng ``court_video``

Chỉ thêm bảng mới. Downgrade xóa bảng (file video trên MinIO không đổi).

Revision ID: b81d4f6a0c37
Revises: c5f20b7d18ae
Create Date: 2026-12-29 16:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b81d4f6a0c37"
down_revision: str | None = "c5f20b7d18ae"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "court_video",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("source_ref", sa.String(length=128), nullable=False),
        sa.Column("court_code", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_s", sa.Float(), nullable=False),
        sa.Column("object_key", sa.String(length=300), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("match_ref", sa.String(length=96), nullable=True),
        sa.Column("speed_kmh", sa.Float(), nullable=True),
        sa.Column("impact_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("kind IN ('play', 'speed')", name=op.f("ck_court_video_kind")),
        sa.CheckConstraint(
            "kind <> 'speed' OR (speed_kmh IS NOT NULL AND impact_at IS NOT NULL)",
            name=op.f("ck_court_video_speed"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_court_video")),
        sa.UniqueConstraint("source_ref", name=op.f("uq_court_video_source_ref")),
    )
    op.create_index("ix_court_video_at", "court_video", ["at"])
    op.create_index(
        "ix_court_video_court_code_kind_at", "court_video", ["court_code", "kind", "at"]
    )


def downgrade() -> None:
    op.drop_table("court_video")
