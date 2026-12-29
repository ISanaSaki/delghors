import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.cli as cli
from app.core.security import hash_password, verify_password
from app.modules.audit import service as audit_service
from app.modules.audit.models import AuditLog
from app.modules.auth.service import (
    CompanionNotFoundError,
    WeakPasswordError,
    reset_companion_password,
)

OLD_PASSWORD = "old-password-123"
NEW_PASSWORD = "new-password-456"
FIXED_NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)


async def _seed_graph(database_url: str) -> dict[str, UUID]:
    ids = {
        "user_id": uuid4(),
        "profile_id": uuid4(),
        "active_companion_session_id": uuid4(),
        "revoked_companion_session_id": uuid4(),
        "elder_session_id": uuid4(),
    }
    now = FIXED_NOW
    rows = [
        {
            "id": ids["active_companion_session_id"],
            "user_id": ids["user_id"],
            "care_profile_id": None,
            "actor_type": "companion",
            "refresh": f"refresh-active-{uuid4().hex}",
            "csrf": f"csrf-active-{uuid4().hex}",
            "expires_at": now + timedelta(days=30),
            "revoked_at": None,
            "revoked_reason": None,
        },
        {
            "id": ids["revoked_companion_session_id"],
            "user_id": ids["user_id"],
            "care_profile_id": None,
            "actor_type": "companion",
            "refresh": f"refresh-revoked-{uuid4().hex}",
            "csrf": f"csrf-revoked-{uuid4().hex}",
            "expires_at": now + timedelta(days=30),
            "revoked_at": now - timedelta(days=2),
            "revoked_reason": "logout",
        },
        {
            "id": ids["elder_session_id"],
            "user_id": None,
            "care_profile_id": ids["profile_id"],
            "actor_type": "elder",
            "refresh": f"refresh-elder-{uuid4().hex}",
            "csrf": f"csrf-elder-{uuid4().hex}",
            "expires_at": now + timedelta(days=365),
            "revoked_at": None,
            "revoked_reason": None,
        },
    ]
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO users ("
                    "id, username, display_name, password_hash, created_at, updated_at"
                    ") VALUES (:id, 'sara', 'سارا', :password_hash, :now, :now)"
                ),
                {
                    "id": ids["user_id"],
                    "password_hash": hash_password(OLD_PASSWORD),
                    "now": now,
                },
            )
            await conn.execute(
                text(
                    "INSERT INTO care_profiles ("
                    "id, created_by_user_id, elder_display_name, status, "
                    "activated_at, dose_generated_through, created_at, updated_at"
                    ") VALUES ("
                    ":id, :created_by, 'مادر', 'active', :now, :now, :now, :now"
                    ")"
                ),
                {
                    "id": ids["profile_id"],
                    "created_by": ids["user_id"],
                    "now": now,
                },
            )
            for row in rows:
                await conn.execute(
                    text(
                        "INSERT INTO auth_sessions ("
                        "id, user_id, care_profile_id, actor_type, "
                        "refresh_token_hash, csrf_token_hash, expires_at, "
                        "revoked_at, revoked_reason"
                        ") VALUES ("
                        ":id, :user_id, :care_profile_id, :actor_type, "
                        ":refresh, :csrf, :expires_at, :revoked_at, :revoked_reason"
                        ")"
                    ),
                    row,
                )
    finally:
        await engine.dispose()
    return ids


def _fetch(database_url: str, sql: str, **params: Any) -> list[dict[str, Any]]:
    async def run() -> list[dict[str, Any]]:
        engine = create_async_engine(database_url)
        try:
            async with engine.connect() as conn:
                result = await conn.execute(text(sql), params)
                return [dict(row._mapping) for row in result]
        finally:
            await engine.dispose()

    return asyncio.run(run())


async def _call_service(
    database_url: str,
    username: str,
    new_password: str,
    *,
    now: datetime,
) -> UUID | None:
    engine = create_async_engine(database_url)
    try:
        sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
        async with sessionmaker() as session:
            return await reset_companion_password(
                session,
                username=username,
                new_password=new_password,
                now=now,
            )
    finally:
        await engine.dispose()


def _assert_state_unchanged(
    database_url: str, ids: dict[str, UUID], old_hash: str
) -> None:
    user = _fetch(
        database_url,
        "SELECT password_hash FROM users WHERE id = :id",
        id=ids["user_id"],
    )[0]
    assert user["password_hash"] == old_hash
    sessions = _fetch(
        database_url,
        "SELECT id, revoked_at, revoked_reason FROM auth_sessions WHERE id = :id",
        id=ids["active_companion_session_id"],
    )
    assert sessions[0]["revoked_at"] is None
    assert sessions[0]["revoked_reason"] is None
    audits = _fetch(database_url, "SELECT * FROM audit_logs")
    assert audits == []


def _seed(database_url: str) -> dict[str, UUID]:
    return asyncio.run(_seed_graph(database_url))


def _run_service(database_url: str, username: str, new_password: str) -> UUID | None:
    return asyncio.run(
        _call_service(database_url, username, new_password, now=FIXED_NOW)
    )


def test_service_reset_success_updates_hash_revokes_companion_only_and_audits(
    database_url: str,
) -> None:
    ids = _seed(database_url)

    result = _run_service(database_url, "  SARA  ", NEW_PASSWORD)

    assert result == ids["user_id"]
    user = _fetch(
        database_url,
        "SELECT password_hash FROM users WHERE id = :id",
        id=ids["user_id"],
    )[0]
    assert user["password_hash"].startswith("$argon2id$")
    assert verify_password(user["password_hash"], NEW_PASSWORD)
    assert not verify_password(user["password_hash"], OLD_PASSWORD)

    sessions = {
        row["id"]: row
        for row in _fetch(
            database_url,
            "SELECT id, revoked_at, revoked_reason FROM auth_sessions",
        )
    }
    active = sessions[ids["active_companion_session_id"]]
    assert active["revoked_at"] == FIXED_NOW
    assert active["revoked_reason"] == "admin_password_reset"
    previously_revoked = sessions[ids["revoked_companion_session_id"]]
    assert previously_revoked["revoked_at"] == FIXED_NOW - timedelta(days=2)
    assert previously_revoked["revoked_reason"] == "logout"
    elder = sessions[ids["elder_session_id"]]
    assert elder["revoked_at"] is None
    assert elder["revoked_reason"] is None
    profiles = _fetch(
        database_url,
        "SELECT COUNT(*) AS n FROM care_profiles WHERE id = :id",
        id=ids["profile_id"],
    )
    assert profiles[0]["n"] == 1

    audits = _fetch(database_url, "SELECT * FROM audit_logs")
    assert len(audits) == 1
    audit = audits[0]
    assert audit["action"] == "companion.password_reset"
    assert audit["actor_type"] == "system"
    assert audit["actor_id"] is None
    assert audit["care_profile_id"] is None
    assert audit["target_type"] == "user"
    assert audit["target_id"] == ids["user_id"]
    assert audit["meta"] == {"via": "admin_cli"}
    assert audit["created_at"] == FIXED_NOW
    serialized = str(audit)
    assert NEW_PASSWORD not in serialized
    assert OLD_PASSWORD not in serialized
    assert "sara" not in serialized.lower()


def test_service_reset_unknown_user_raises_and_changes_nothing(
    database_url: str,
) -> None:
    ids = _seed(database_url)
    old_hash = _fetch(database_url, "SELECT password_hash FROM users")[0][
        "password_hash"
    ]

    with pytest.raises(CompanionNotFoundError):
        _run_service(database_url, "nobody", NEW_PASSWORD)

    _assert_state_unchanged(database_url, ids, old_hash)


@pytest.mark.parametrize("new_password", ["short", "x" * 129])
def test_service_reset_rejects_weak_password_and_changes_nothing(
    database_url: str, new_password: str
) -> None:
    ids = _seed(database_url)
    old_hash = _fetch(database_url, "SELECT password_hash FROM users")[0][
        "password_hash"
    ]

    with pytest.raises(WeakPasswordError):
        _run_service(database_url, "sara", new_password)

    _assert_state_unchanged(database_url, ids, old_hash)


def test_service_reset_rolls_back_when_audit_insert_fails(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = _seed(database_url)
    old_hash = _fetch(database_url, "SELECT password_hash FROM users")[0][
        "password_hash"
    ]

    def failing_audit(session: Any, **_: Any) -> None:
        # Missing NOT NULL action fails on commit, after password/session changes
        # have been flushed inside the same transaction.
        session.add(AuditLog(actor_type="system", action=None))

    monkeypatch.setattr(audit_service, "write_audit", failing_audit)

    with pytest.raises(IntegrityError):
        _run_service(database_url, "sara", NEW_PASSWORD)

    _assert_state_unchanged(database_url, ids, old_hash)


def _patch_prompts(monkeypatch: pytest.MonkeyPatch, *responses: str) -> list[str]:
    values = iter(responses)
    prompts: list[str] = []

    def fake_getpass(prompt: str = "") -> str:
        prompts.append(prompt)
        return next(values)

    monkeypatch.setattr(cli.getpass, "getpass", fake_getpass)
    return prompts


def test_cli_reset_success_prompts_twice_and_prints_no_secret(
    database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    ids = _seed(database_url)
    prompts = _patch_prompts(monkeypatch, NEW_PASSWORD, NEW_PASSWORD)

    code = cli.main(["reset-companion-password", "--username", "SARA"])

    captured = capsys.readouterr()
    assert code == 0
    assert len(prompts) == 2
    assert prompts[0] and prompts[1]
    assert "Companion password updated" in captured.out
    assert captured.err == ""
    combined = captured.out + captured.err
    assert NEW_PASSWORD not in combined
    assert OLD_PASSWORD not in combined

    user = _fetch(
        database_url,
        "SELECT password_hash FROM users WHERE id = :id",
        id=ids["user_id"],
    )[0]
    assert verify_password(user["password_hash"], NEW_PASSWORD)
    sessions = {
        row["id"]: row
        for row in _fetch(
            database_url,
            "SELECT id, revoked_at, revoked_reason FROM auth_sessions",
        )
    }
    assert (
        sessions[ids["active_companion_session_id"]]["revoked_reason"]
        == "admin_password_reset"
    )
    assert sessions[ids["elder_session_id"]]["revoked_at"] is None
    audits = _fetch(database_url, "SELECT * FROM audit_logs")
    assert len(audits) == 1
    assert audits[0]["action"] == "companion.password_reset"
    assert audits[0]["meta"] == {"via": "admin_cli"}
    assert "sara" not in str(audits[0]).lower()


def test_cli_reset_unknown_user_exits_nonzero_and_changes_nothing(
    database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    ids = _seed(database_url)
    old_hash = _fetch(database_url, "SELECT password_hash FROM users")[0][
        "password_hash"
    ]
    prompts = _patch_prompts(monkeypatch, NEW_PASSWORD, NEW_PASSWORD)

    code = cli.main(["reset-companion-password", "--username", "nobody"])

    captured = capsys.readouterr()
    assert code == 1
    assert len(prompts) == 2
    assert captured.out == ""
    assert "not found" in captured.err.lower()
    assert NEW_PASSWORD not in captured.out + captured.err
    _assert_state_unchanged(database_url, ids, old_hash)


def test_cli_reset_mismatched_password_exits_nonzero_and_changes_nothing(
    database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    ids = _seed(database_url)
    old_hash = _fetch(database_url, "SELECT password_hash FROM users")[0][
        "password_hash"
    ]
    prompts = _patch_prompts(monkeypatch, NEW_PASSWORD, "different-password")

    code = cli.main(["reset-companion-password", "--username", "sara"])

    captured = capsys.readouterr()
    assert code == 1
    assert len(prompts) == 2
    assert "do not match" in captured.err.lower()
    combined = captured.out + captured.err
    assert NEW_PASSWORD not in combined
    assert "different-password" not in combined
    _assert_state_unchanged(database_url, ids, old_hash)


@pytest.mark.parametrize("new_password", ["short", "x" * 129])
def test_cli_reset_weak_password_exits_nonzero_and_changes_nothing(
    database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    new_password: str,
) -> None:
    ids = _seed(database_url)
    old_hash = _fetch(database_url, "SELECT password_hash FROM users")[0][
        "password_hash"
    ]
    _patch_prompts(monkeypatch, new_password, new_password)

    code = cli.main(["reset-companion-password", "--username", "sara"])

    captured = capsys.readouterr()
    assert code == 1
    assert "8 to 128" in captured.err
    assert new_password not in captured.out + captured.err
    _assert_state_unchanged(database_url, ids, old_hash)


def test_cli_reset_rejects_password_argument(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    prompts = _patch_prompts(monkeypatch, NEW_PASSWORD, NEW_PASSWORD)

    with pytest.raises(SystemExit) as exc_info:
        cli.main(
            [
                "reset-companion-password",
                "--username",
                "sara",
                "--password",
                NEW_PASSWORD,
            ]
        )

    assert exc_info.value.code == 2
    assert prompts == []
    assert "unrecognized arguments" in capsys.readouterr().err


def test_cli_reset_ignores_password_environment_variable(
    database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    ids = _seed(database_url)
    old_hash = _fetch(database_url, "SELECT password_hash FROM users")[0][
        "password_hash"
    ]
    monkeypatch.setenv("RESET_PASSWORD", NEW_PASSWORD)
    monkeypatch.setenv("COMPANION_PASSWORD", NEW_PASSWORD)

    def cancelled_prompt(prompt: str = "") -> str:
        raise EOFError

    monkeypatch.setattr(cli.getpass, "getpass", cancelled_prompt)

    code = cli.main(["reset-companion-password", "--username", "sara"])

    captured = capsys.readouterr()
    assert code == 1
    assert "cancelled" in captured.err.lower()
    assert NEW_PASSWORD not in captured.out + captured.err
    _assert_state_unchanged(database_url, ids, old_hash)
