"""Migration ``4e8b1d6c92fa``: email cũ chưa xác minh; hạ cấp xóa mã gửi qua email (cần DB)."""

import asyncio

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from tests.conftest import BACKEND_DIR

BEFORE = "7c2d5e9a41b6"
TARGET = "4e8b1d6c92fa"
REAL_URL = settings.DATABASE_URL
MIG_URL = make_url(REAL_URL).set(database=f"{make_url(REAL_URL).database}_mig_email")
PURPOSES = "SELECT unnest(enum_range(NULL::otp_purpose))::text"


async def migrate(fn, revision: str) -> None:
    config = Config()
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    old = settings.DATABASE_URL
    settings.DATABASE_URL = MIG_URL.render_as_string(hide_password=False)
    try:
        await asyncio.to_thread(fn, config, revision)
    finally:
        settings.DATABASE_URL = old


async def run(sql: str) -> list:
    engine = create_async_engine(MIG_URL)
    try:
        async with engine.begin() as conn:
            result = await conn.execute(text(sql))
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


async def test_upgrade_then_downgrade(old_db):
    await run(
        "INSERT INTO customer (kind, member_code, full_name, phone, is_active, email)"
        " VALUES ('member', 'HV0001', 'Lan', '0900000001', true, 'lan@gmail.com')"
    )
    await migrate(command.upgrade, TARGET)
    # Email đã có từ trước: không ai tự nhiên thành "đã xác minh"
    assert await run("SELECT email, email_verified_at FROM customer") == [("lan@gmail.com", None)]
    assert ("email_verify",) in await run(PURPOSES)

    await run(
        "INSERT INTO otp_codes (purpose, phone, code_hash, expires_at, email) VALUES"
        " ('password_reset', '0900000001', 'a', now(), NULL),"
        " ('password_reset', '0900000002', 'b', now(), 'x@gmail.com'),"
        " ('email_verify', '0900000003', 'c', now(), 'y@gmail.com')"
    )
    await migrate(command.downgrade, BEFORE)
    # Mã qua email không được ở lại: code cũ sẽ coi là mã tới SĐT
    assert await run("SELECT phone FROM otp_codes") == [("0900000001",)]
    assert await run(PURPOSES) == [
        ("password_reset",),
        ("phone_verify",),
        ("booking_phone",),
        ("register",),
    ]
    await migrate(command.upgrade, TARGET)
