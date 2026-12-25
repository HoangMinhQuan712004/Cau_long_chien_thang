"""email otp: xác minh email hồ sơ, quên mật khẩu bằng mã qua email

- ``customer.email_verified_at``: lúc hội viên nhập đúng mã gửi tới email hồ sơ. Email đã có từ
  trước để NULL (chưa xác minh) – không ai được tự đánh dấu.
- ``otp_codes.email``: địa chỉ nhận mã; NULL = mã gửi tới SĐT.
- ``otp_purpose`` thêm ``email_verify``.

Downgrade: xóa mọi mã gửi qua email trước khi bỏ cột – thiếu cột, code cũ coi mã đó là mã tới SĐT
và sẽ ghi "đã xác minh SĐT".

Revision ID: 4e8b1d6c92fa
Revises: 7c2d5e9a41b6
Create Date: 2026-12-25 10:20:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "4e8b1d6c92fa"
down_revision: str | None = "7c2d5e9a41b6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ADD VALUE không chạy được trong transaction khi giá trị được dùng ngay -> autocommit block
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE otp_purpose ADD VALUE IF NOT EXISTS 'email_verify'")
    op.add_column("otp_codes", sa.Column("email", sa.String(length=255), nullable=True))
    op.add_column(
        "customer", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("customer", "email_verified_at")
    op.execute("DELETE FROM otp_codes WHERE email IS NOT NULL OR purpose = 'email_verify'")
    op.drop_column("otp_codes", "email")
    # Bỏ giá trị enum: dựng lại kiểu không có 'email_verify'
    op.execute("ALTER TYPE otp_purpose RENAME TO otp_purpose_old")
    op.execute(
        "CREATE TYPE otp_purpose AS ENUM"
        " ('password_reset', 'phone_verify', 'booking_phone', 'register')"
    )
    op.execute(
        "ALTER TABLE otp_codes ALTER COLUMN purpose TYPE otp_purpose"
        " USING purpose::text::otp_purpose"
    )
    op.execute("DROP TYPE otp_purpose_old")
