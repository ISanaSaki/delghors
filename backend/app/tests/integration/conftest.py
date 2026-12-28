import asyncio
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import command

BACKEND_DIR = Path(__file__).resolve().parents[3]
DEFAULT_TEST_DATABASE_URL = (
    "postgresql+asyncpg://delghors:delghors_dev_only@localhost:5433/delghors_test"
)
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_DATABASE_URL)

ALL_TABLES = (
    "audit_logs",
    "elder_login_challenges",
    "auth_sessions",
    "appointments",
    "dose_events",
    "schedules",
    "medications",
    "pill_boxes",
    "companion_links",
    "care_profiles",
    "users",
)


async def _ensure_database(url: str) -> None:
    parsed = make_url(url)
    db_name = parsed.database
    if not db_name or not db_name.replace("_", "").isalnum():
        raise RuntimeError(f"Unsafe test database name: {db_name!r}")
    admin_url = parsed.set(database="postgres")
    engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            exists = await conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": db_name},
            )
            if not exists:
                await conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    finally:
        await engine.dispose()


def alembic_config() -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    return config


async def _truncate_all(url: str) -> None:
    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f"TRUNCATE TABLE {', '.join(ALL_TABLES)} CASCADE"))
    finally:
        await engine.dispose()


@pytest.fixture(scope="session")
def database_url() -> str:
    asyncio.run(_ensure_database(TEST_DATABASE_URL))
    return TEST_DATABASE_URL


@pytest.fixture(scope="session", autouse=True)
def migrated_database(database_url: str) -> Iterator[None]:
    config = alembic_config()
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    yield


@pytest.fixture(autouse=True)
def clean_database(database_url: str, migrated_database: None) -> Iterator[None]:
    asyncio.run(_truncate_all(database_url))
    yield
