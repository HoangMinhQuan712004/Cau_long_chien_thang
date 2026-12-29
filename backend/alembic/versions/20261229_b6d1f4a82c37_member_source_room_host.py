"""Nguồn hội viên ``room_host``: Host tự thêm khách vãng lai vào phòng chơi (mục 335)

Chỉ nới CHECK của ``customer.source``, không đổi dữ liệu. Downgrade giữ hội viên, đưa nguồn về
``counter``.

Revision ID: b6d1f4a82c37
Revises: c5f20b7d18ae
Create Date: 2026-12-29 19:30:00.000000

"""

from collections.abc import Sequence

from alembic import op

revision: str = "b6d1f4a82c37"
down_revision: str | None = "c5f20b7d18ae"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAME = "ck_customer_source"


def upgrade() -> None:
    op.drop_constraint(op.f(NAME), "customer", type_="check")
    op.create_check_constraint(
        op.f(NAME), "customer", "source IN ('counter', 'self_register', 'room_host')"
    )


def downgrade() -> None:
    op.execute("UPDATE customer SET source = 'counter' WHERE source = 'room_host'")
    op.drop_constraint(op.f(NAME), "customer", type_="check")
    op.create_check_constraint(op.f(NAME), "customer", "source IN ('counter', 'self_register')")
