"""Migration ``9a3c7e1f5b20``: mặc định hiện tên; ai đã tự tắt thì giữ Tắt (cần DB)."""

import asyncio
import json

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.audit import audit_changes, audit_detail
from app.core.config import settings
from app.modules.members.self_service import SELF_LABELS
from tests.conftest import BACKEND_DIR

BEFORE = "4e8b1d6c92fa"
TARGET = "9a3c7e1f5b20"
REAL_URL = settings.DATABASE_URL
MIG_URL = make_url(REAL_URL).set(database=f"{make_url(REAL_URL).database}_mig_show_name")


async def migrate(fn, revision: str) -> None:
    config = Config()
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    old = settings.DATABASE_URL
    settings.DATABASE_URL = MIG_URL.render_as_string(hide_password=False)
    try:
        await asyncio.to_thread(fn, config, revision)
    finally:
        settings.DATABASE_URL = old


async def run(sql: str, **params) -> list:
    engine = create_async_engine(MIG_URL)
    try:
        async with engine.begin() as conn:
            result = await conn.execute(text(sql), params)
            return [tuple(r) for r in result] if result.returns_rows else []
    finally:
        await engine.dispose()


@pytest.fixture
async def old_db():
    server = create_async_engine(
        make_url(REAL_URL).set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    drop = text(f"DROP DATABASE IF EXISTS {MIG_URL.database} WITH (FORCE)")
    async with server.connect() as c:
        await c.execute(drop)
        await c.execute(text(f"CREATE DATABASE {MIG_URL.database}"))
    await migrate(command.upgrade, BEFORE)
    yield
    async with server.connect() as c:
        await c.execute(drop)
    await server.dispose()


def change(key: str, before: str, after: str) -> dict:
    """Dòng nhật ký đúng như ``update_profile`` ghi."""
    return audit_detail("HV", None, audit_changes(SELF_LABELS, {key: before}, {key: after}))


ON = change("show_on_records", "Tắt", "Bật")
OFF = change("show_on_records", "Bật", "Tắt")
OTHER = change("nickname", "A", "B")


async def add(code: str | None, phone: str, *history: dict) -> None:
    await run(
        "INSERT INTO customer (kind, member_code, full_name, phone, is_active, version)"
        " VALUES (:kind, :code, 'Lan', :phone, true, 3)",
        kind="member" if code else "temp",
        code=code,
        phone=phone,
    )
    for detail in history:
        await log(code, detail)


async def log(code: str | None, detail: dict, at: str = "now()") -> None:
    await run(
        "INSERT INTO audit_log (actor_type, actor_label, action, entity_type, entity_code,"
        f" detail, at) VALUES ('customer', 'Lan', 'member.self_update', 'customer', :code,"
        f" CAST(:detail AS jsonb), {at})",
        code=code,
        detail=json.dumps(detail),
    )


SWITCHES = "SELECT phone, show_on_records FROM customer ORDER BY phone"


async def test_upgrade_then_downgrade(old_db):
    await add("HV0001", "0900000001")  # chưa chạm
    await add("HV0002", "0900000002", ON, OFF)
    await add("HV0003", "0900000003", ON, OFF, ON)  # để cột Tắt: lần gần nhất trong nhật ký thắng
    await add("HV0004", "0900000004", OTHER)
    await add("HV0005", "0900000005", {"changes": {"show_on_records": [True, False]}})
    await add("HV0006", "0900000006", ON, OFF, OTHER)
    await add("HV0007", "0900000007")
    await log("HV0007", OFF, at="now() - interval '1 day'")  # của người trước từng dùng mã này
    await add(None, "0900000008")  # hồ sơ tạm
    stamps = "SELECT phone, version, updated_at FROM customer ORDER BY phone"
    before = await run(stamps)

    await migrate(command.upgrade, TARGET)
    kept_off = {"0900000002", "0900000005", "0900000006"}
    expected = [(f"090000000{i}", f"090000000{i}" not in kept_off) for i in range(1, 9)]
    assert await run(SWITCHES) == expected
    assert await run(stamps) == before
    await add("HV0010", "0900000010")  # hội viên mới
    assert (await run(SWITCHES))[-1] == ("0900000010", True)

    await migrate(command.downgrade, BEFORE)
    assert await run(SWITCHES) == [*expected, ("0900000010", True)]  # dữ liệu giữ nguyên
    await add("HV0011", "0900000011")
    assert (await run(SWITCHES))[-1] == ("0900000011", False)
    await migrate(command.upgrade, TARGET)
