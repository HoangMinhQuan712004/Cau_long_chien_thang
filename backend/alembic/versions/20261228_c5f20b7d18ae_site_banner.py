"""Ảnh quảng cáo ở Tổng quan hội viên: bảng ``site_banner``

Downgrade xóa bảng, mất ảnh đã tải lên.

Revision ID: c5f20b7d18ae
Revises: 9a3c7e1f5b20
Create Date: 2026-12-28 15:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c5f20b7d18ae"
down_revision: str | None = "9a3c7e1f5b20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "site_banner",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("content_type", sa.String(length=30), nullable=False),
        sa.Column("bytes", sa.LargeBinary(), nullable=False),
        sa.Column("etag", sa.String(length=32), nullable=False),
        sa.Column("description", sa.String(length=150), nullable=False),
        sa.Column("link", sa.String(length=500), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_by_label", sa.String(length=100), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_site_banner")),
    )


def downgrade() -> None:
    op.drop_table("site_banner")
