import asyncio
from typing import Any

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import command
from app.db.base import Base, import_models
from app.tests.integration.conftest import alembic_config

EXPECTED_TABLES = {
    "users",
    "care_profiles",
    "companion_links",
    "pill_boxes",
    "medications",
    "schedules",
    "dose_events",
    "appointments",
    "auth_sessions",
    "elder_login_challenges",
    "audit_logs",
}


async def _table_names(url: str) -> set[str]:
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            names = await conn.run_sync(
                lambda sync_conn: inspect(sync_conn).get_table_names()
            )
        return set(names)
    finally:
        await engine.dispose()


async def _column_names(url: str, table: str) -> set[str]:
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            columns = await conn.run_sync(
                lambda sync_conn: inspect(sync_conn).get_columns(table)
            )
        return {column["name"] for column in columns}
    finally:
        await engine.dispose()


async def _indexes(url: str, table: str) -> dict[str, dict[str, Any]]:
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            indexes = await conn.run_sync(
                lambda sync_conn: inspect(sync_conn).get_indexes(table)
            )
        return {index["name"]: index for index in indexes}
    finally:
        await engine.dispose()


async def _checks(url: str, table: str) -> set[str]:
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            checks = await conn.run_sync(
                lambda sync_conn: inspect(sync_conn).get_check_constraints(table)
            )
        return {check["name"] for check in checks}
    finally:
        await engine.dispose()


async def _metadata_diff(url: str) -> list[Any]:
    import_models()
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:

            def compare(sync_conn: Any) -> list[Any]:
                context = MigrationContext.configure(
                    sync_conn, opts={"compare_type": True}
                )
                return compare_metadata(context, Base.metadata)

            return await conn.run_sync(compare)
    finally:
        await engine.dispose()


def test_upgrade_head_creates_phase_1_tables(
    database_url: str, migrated_database: None
) -> None:
    tables = asyncio.run(_table_names(database_url))

    assert tables >= EXPECTED_TABLES
    assert "alembic_version" in tables


def test_key_columns_exist(database_url: str, migrated_database: None) -> None:
    profile_columns = asyncio.run(_column_names(database_url, "care_profiles"))
    dose_columns = asyncio.run(_column_names(database_url, "dose_events"))

    assert "dose_generated_through" in profile_columns
    assert "pre_confirm_status" in dose_columns
    assert "confirmation_timing" in dose_columns
    assert "snoozed_until" in dose_columns


def test_partial_unique_indexes_and_checks_exist(
    database_url: str, migrated_database: None
) -> None:
    medication_indexes = asyncio.run(_indexes(database_url, "medications"))
    dose_indexes = asyncio.run(_indexes(database_url, "dose_events"))
    profile_checks = asyncio.run(_checks(database_url, "care_profiles"))
    dose_checks = asyncio.run(_checks(database_url, "dose_events"))

    assert medication_indexes["uq_medications_profile_compartment"]["unique"]
    assert dose_indexes["uq_dose_events_schedule_scheduled_active"]["unique"]
    assert "ck_care_profiles_lifecycle_valid" in profile_checks
    assert "ck_dose_events_confirmation_consistency" in dose_checks
    assert "ck_dose_events_snoozed_until_consistency" in dose_checks


def test_downgrade_base_and_upgrade_head_on_empty_database(
    database_url: str, migrated_database: None
) -> None:
    config = alembic_config()

    command.downgrade(config, "base")
    tables_after_downgrade = asyncio.run(_table_names(database_url))
    assert tables_after_downgrade <= {"alembic_version"}
    assert not (EXPECTED_TABLES & tables_after_downgrade)

    command.upgrade(config, "head")
    tables_after_upgrade = asyncio.run(_table_names(database_url))
    assert tables_after_upgrade >= EXPECTED_TABLES


def test_models_match_migrated_schema(
    database_url: str, migrated_database: None
) -> None:
    assert asyncio.run(_metadata_diff(database_url)) == []
