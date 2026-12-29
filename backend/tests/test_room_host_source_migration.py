"""Migration ``b6d1f4a82c37``: nguồn hội viên ``room_host``; hạ cấp đưa về ``counter`` (cần DB)."""

import pytest
from alembic import command
from sqlalchemy.exc import IntegrityError

from tests import test_email_otp_migration as base
from tests.test_email_otp_migration import migrate, run

BEFORE = "b81d4f6a0c37"
TARGET = "b6d1f4a82c37"
old_db = base.old_db
ADD = (
    "INSERT INTO customer (kind, member_code, full_name, phone, is_active, source)"
    " VALUES ('member', '{code}', 'Lan', '{phone}', true, '{source}')"
)


async def test_upgrade_then_downgrade(old_db):
    await migrate(command.upgrade, BEFORE)
    with pytest.raises(IntegrityError):
        await run(ADD.format(code="HV0001", phone="0900000001", source="room_host"))
    await migrate(command.upgrade, TARGET)
    await run(ADD.format(code="HV0001", phone="0900000001", source="room_host"))
    await run(ADD.format(code="HV0002", phone="0900000002", source="self_register"))
    with pytest.raises(IntegrityError):
        await run(ADD.format(code="HV0003", phone="0900000003", source="khac"))

    await migrate(command.downgrade, BEFORE)  # không mất hội viên nào
    rows = await run("SELECT member_code, source FROM customer ORDER BY member_code")
    assert rows == [("HV0001", "counter"), ("HV0002", "self_register")]
    await migrate(command.upgrade, TARGET)
