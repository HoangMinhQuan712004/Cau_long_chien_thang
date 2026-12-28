"""hiện tên hội viên mặc định: ``customer.show_on_records`` mặc định Bật

Chủ dự án chốt 28/12: Bảng xếp hạng, Video & kỷ lục, TV hiện tên; ai không muốn thì tự tắt.
Bật cho cả hồ sơ đang có, trừ người đã tự gạt sang Tắt (theo lần đổi công tắc gần nhất trong
nhật ký ``member.self_update``). Không tăng ``version``, không đổi ``updated_at``.

Downgrade chỉ trả mặc định về Tắt, không đổi lại dữ liệu: không biết ai đã tự bật sau đó.

Revision ID: 9a3c7e1f5b20
Revises: 4e8b1d6c92fa
Create Date: 2026-12-28 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9a3c7e1f5b20"
down_revision: str | None = "4e8b1d6c92fa"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LABEL = "Hiện trên Video & kỷ lục"  # tên ô trong nhật ký, chưa từng đổi


def _switched_on(detail: dict) -> bool | None:
    """Công tắc sau dòng nhật ký này; None = dòng không đổi công tắc."""
    changes = detail.get("changes")
    if isinstance(changes, dict):  # dòng ghi ngày 31/10, trước e4a3c2a: {tên cột: [trước, sau]}
        pair = changes.get("show_on_records")
        return None if pair is None else pair[1]
    return next((c["after"] == "Bật" for c in changes or [] if c["field"] == LABEL), None)


def turn_names_on(conn: sa.Connection) -> None:
    # at >= created_at: mã HV của hồ sơ đã xóa có thể được cấp lại cho người khác
    rows = conn.execute(
        sa.text(
            "SELECT c.id, a.detail FROM customer c"
            " JOIN audit_log a ON a.entity_code = c.member_code AND a.at >= c.created_at"
            " WHERE a.action = 'member.self_update' AND a.entity_type = 'customer'"
            " ORDER BY a.at, a.id"
        ).columns(id=sa.BigInteger, detail=sa.JSON)
    )
    latest: dict[int, bool] = {}
    for customer_id, detail in rows:
        on = _switched_on(detail)
        if on is not None:
            latest[customer_id] = on
    keep_off = [customer_id for customer_id, on in latest.items() if not on]
    conn.execute(
        sa.text(
            "UPDATE customer SET show_on_records = true"
            " WHERE show_on_records = false AND id NOT IN :keep_off"
        ).bindparams(sa.bindparam("keep_off", expanding=True, type_=sa.BigInteger)),
        {"keep_off": keep_off},
    )


def upgrade() -> None:
    op.alter_column("customer", "show_on_records", server_default=sa.text("true"))
    turn_names_on(op.get_bind())


def downgrade() -> None:
    op.alter_column("customer", "show_on_records", server_default=sa.text("false"))
