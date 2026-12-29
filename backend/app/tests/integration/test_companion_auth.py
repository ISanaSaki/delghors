import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.api.v1.deps import get_now
from app.core.config import Settings, get_settings
from app.core.security import create_access_token, hash_token
from app.main import app

FIXED_NOW = datetime(2026, 12, 28, 10, 0, tzinfo=UTC)
PASSWORD = "correct-horse-battery"
REGISTER_PAYLOAD = {
    "username": "sara",
    "display_name": "سارا",
    "password": PASSWORD,
}


class FakeClock:
    def __init__(self) -> None:
        self.now = FIXED_NOW

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


@pytest.fixture()
def clock() -> Any:
    fake = FakeClock()
    app.dependency_overrides[get_now] = lambda: fake.now
    yield fake
    app.dependency_overrides.pop(get_now, None)


@pytest.fixture()
def override_settings() -> Any:
    base = get_settings()

    def apply(**changes: Any) -> Settings:
        data = base.model_dump()
        data.update(changes)
        settings = Settings(_env_file=None, **data)
        app.dependency_overrides[get_settings] = lambda: settings
        return settings

    yield apply
    app.dependency_overrides.pop(get_settings, None)


def _fetch_rows(database_url: str, sql: str, **params: Any) -> list[dict[str, Any]]:
    async def run() -> list[dict[str, Any]]:
        engine = create_async_engine(database_url)
        try:
            async with engine.connect() as conn:
                result = await conn.execute(text(sql), params)
                return [dict(row._mapping) for row in result]
        finally:
            await engine.dispose()

    return asyncio.run(run())


def _execute_write(database_url: str, sql: str, **params: Any) -> list[dict[str, Any]]:
    async def run() -> list[dict[str, Any]]:
        engine = create_async_engine(database_url)
        try:
            async with engine.begin() as conn:
                result = await conn.execute(text(sql), params)
                return (
                    [dict(row._mapping) for row in result]
                    if result.returns_rows
                    else []
                )
        finally:
            await engine.dispose()

    return asyncio.run(run())


def _set_cookie_lines(response: Any) -> dict[str, str]:
    lines: dict[str, str] = {}
    for line in response.headers.get_list("set-cookie"):
        name = line.split("=", 1)[0].strip()
        lines[name] = line
    return lines


def _cookie_value(response: Any, name: str) -> str:
    line = _set_cookie_lines(response)[name]
    return line.split(";", 1)[0].split("=", 1)[1]


def _assert_session_cookie_attrs(response: Any) -> None:
    lines = _set_cookie_lines(response)
    refresh = lines["dg_refresh"].lower()
    csrf = lines["dg_csrf"].lower()
    assert "httponly" in refresh
    assert "samesite=lax" in refresh
    assert "path=/api/v1/auth" in refresh
    assert "max-age=2592000" in refresh
    assert "httponly" not in csrf
    assert "samesite=lax" in csrf
    assert "path=/" in csrf
    assert "max-age=2592000" in csrf


def _register(client: TestClient, **overrides: Any) -> Any:
    payload = {**REGISTER_PAYLOAD, **overrides}
    return client.post("/api/v1/auth/companion/register", json=payload)


def _post_with_cookies(
    client: TestClient,
    path: str,
    cookies: dict[str, str],
    *,
    csrf: str | None = None,
) -> Any:
    client.cookies.clear()
    headers = {"Cookie": "; ".join(f"{k}={v}" for k, v in cookies.items())}
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return client.post(path, headers=headers)


def test_register_success_cookies_storage_and_audit(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
) -> None:
    response = _register(client, username="  Sara  ")

    assert response.status_code == 201
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 900
    assert body["actor_type"] == "companion"
    assert body["session_stage"] == "full"
    assert body["profile"] is None
    assert body["user"]["username"] == "sara"
    assert body["user"]["display_name"] == "سارا"
    assert body["access_token"]
    _assert_session_cookie_attrs(response)
    refresh_token = _cookie_value(response, "dg_refresh")
    csrf_token = _cookie_value(response, "dg_csrf")

    users = _fetch_rows(
        database_url,
        "SELECT id, username, display_name, password_hash FROM users",
    )
    assert len(users) == 1
    user = users[0]
    assert user["username"] == "sara"
    assert user["display_name"] == "سارا"
    assert user["password_hash"] != PASSWORD
    assert user["password_hash"].startswith("$argon2id$")

    sessions = _fetch_rows(
        database_url,
        "SELECT * FROM auth_sessions",
    )
    assert len(sessions) == 1
    auth_session = sessions[0]
    assert str(auth_session["user_id"]) == body["user"]["id"]
    assert auth_session["care_profile_id"] is None
    assert auth_session["actor_type"] == "companion"
    assert auth_session["refresh_token_hash"] != refresh_token
    assert auth_session["csrf_token_hash"] != csrf_token
    assert auth_session["refresh_token_hash"] == hash_token(refresh_token)
    assert auth_session["csrf_token_hash"] == hash_token(csrf_token)
    assert auth_session["expires_at"] == FIXED_NOW + timedelta(days=30)
    assert auth_session["revoked_at"] is None

    audits = _fetch_rows(database_url, "SELECT * FROM audit_logs")
    assert len(audits) == 1
    audit = audits[0]
    assert audit["action"] == "companion.registered"
    assert audit["actor_type"] == "companion"
    assert str(audit["actor_id"]) == str(user["id"])
    assert audit["care_profile_id"] is None
    assert str(audit["target_id"]) == str(user["id"])
    assert audit["meta"] == {}
    assert PASSWORD not in str(audit)
    assert "sara" not in str(audit).lower()


def test_register_rejects_duplicate_username_case_insensitively(
    client: TestClient, database_url: str
) -> None:
    assert _register(client).status_code == 201

    response = _register(client, username="SARA", display_name="سارا دوم")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "username_taken"
    rows = _fetch_rows(database_url, "SELECT COUNT(*) AS n FROM users")
    assert rows[0]["n"] == 1
    audits = _fetch_rows(database_url, "SELECT COUNT(*) AS n FROM audit_logs")
    assert audits[0]["n"] == 1


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("username", "ab"),
        ("username", "-bad"),
        ("username", "has space"),
        ("username", "bad!"),
        ("display_name", ""),
        ("display_name", "   "),
        ("display_name", "x" * 81),
        ("password", "short"),
        ("password", "x" * 129),
    ],
)
def test_register_validation_rules(
    client: TestClient,
    database_url: str,
    field: str,
    value: str,
) -> None:
    response = _register(client, **{field: value})

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert any(detail["field"] == field for detail in error["details"])
    rows = _fetch_rows(database_url, "SELECT COUNT(*) AS n FROM users")
    assert rows[0]["n"] == 0


def test_register_rate_limit_and_window_reset(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    override_settings: Any,
) -> None:
    override_settings(register_max_per_hour=2)

    assert _register(client, username="user1").status_code == 201
    assert _register(client, username="user2").status_code == 201
    response = _register(client, username="user3")

    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"
    retry_after = int(response.headers["Retry-After"])
    assert 1 <= retry_after <= 3600
    rows = _fetch_rows(database_url, "SELECT COUNT(*) AS n FROM users")
    assert rows[0]["n"] == 2

    clock.advance(hours=1, seconds=1)
    assert _register(client, username="user3").status_code == 201


def test_login_success_failure_and_audit(client: TestClient, database_url: str) -> None:
    register_response = _register(client)
    user_id = register_response.json()["user"]["id"]
    client.cookies.clear()

    response = client.post(
        "/api/v1/auth/companion/login",
        json={"username": "  SARA  ", "password": PASSWORD},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["actor_type"] == "companion"
    assert body["session_stage"] == "full"
    assert body["user"]["id"] == user_id
    _assert_session_cookie_attrs(response)
    sessions = _fetch_rows(
        database_url,
        "SELECT COUNT(*) AS n FROM auth_sessions WHERE revoked_at IS NULL",
    )
    assert sessions[0]["n"] == 2

    client.cookies.clear()
    bad = client.post(
        "/api/v1/auth/companion/login",
        json={"username": "sara", "password": "wrong-password"},
    )
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "invalid_credentials"

    unknown = client.post(
        "/api/v1/auth/companion/login",
        json={"username": "nobody", "password": PASSWORD},
    )
    assert unknown.status_code == 401
    assert unknown.json()["error"]["code"] == "invalid_credentials"

    audits = _fetch_rows(
        database_url,
        "SELECT * FROM audit_logs WHERE action = 'companion.login_failed'",
    )
    assert len(audits) == 2
    by_actor = {
        str(row["actor_id"]) if row["actor_id"] else None: row for row in audits
    }
    known = by_actor[user_id]
    assert known["actor_type"] == "companion"
    assert known["meta"] == {}
    assert PASSWORD not in str(known)
    unknown_row = by_actor[None]
    assert unknown_row["actor_id"] is None
    assert "wrong-password" not in str(known)
    assert "nobody" not in str(unknown_row).lower()


def test_login_rate_limit_and_successful_login_resets_counter(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    override_settings: Any,
) -> None:
    override_settings(login_max_failures=2, login_window_minutes=15)
    assert _register(client).status_code == 201
    client.cookies.clear()

    def attempt(password: str) -> Any:
        client.cookies.clear()
        return client.post(
            "/api/v1/auth/companion/login",
            json={"username": "sara", "password": password},
        )

    assert attempt("wrong-1").status_code == 401
    assert attempt(PASSWORD).status_code == 200
    client.cookies.clear()
    assert attempt("wrong-2").status_code == 401
    assert attempt("wrong-3").status_code == 401
    limited = attempt(PASSWORD)
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"
    retry_after = int(limited.headers["Retry-After"])
    assert 1 <= retry_after <= 900
    rows = _fetch_rows(
        database_url,
        "SELECT COUNT(*) AS n FROM audit_logs WHERE action = 'companion.login_failed'",
    )
    assert rows[0]["n"] == 3

    clock.advance(minutes=15, seconds=1)
    assert attempt(PASSWORD).status_code == 200


def test_me_rejects_signed_token_for_unknown_or_server_revoked_session(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    registered = _register(client)
    access = registered.json()["access_token"]
    session_id = _cookie_value(registered, "dg_refresh").split(".", 1)[0]
    client.cookies.clear()

    forged = create_access_token(
        session_id=uuid4(),
        actor_type="companion",
        now=FIXED_NOW,
        ttl_seconds=900,
        secret_key=get_settings().secret_key,
    )
    unknown = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {forged}"}
    )
    assert unknown.status_code == 401
    assert unknown.json()["error"]["code"] == "unauthorized"

    rows = _execute_write(
        database_url,
        "UPDATE auth_sessions SET revoked_at = :now, revoked_reason = 'test' "
        "WHERE id = CAST(:sid AS uuid) RETURNING id",
        now=clock.now,
        sid=session_id,
    )
    assert len(rows) == 1
    revoked = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"}
    )
    assert revoked.status_code == 401
    assert revoked.json()["error"]["code"] == "unauthorized"


def test_refresh_rejects_unknown_session(client: TestClient) -> None:
    registered = _register(client)
    csrf = _cookie_value(registered, "dg_csrf")
    client.cookies.clear()

    unknown_refresh = f"{uuid4()}.{'a' * 43}"
    unknown = _post_with_cookies(
        client,
        "/api/v1/auth/refresh",
        {"dg_refresh": unknown_refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert unknown.status_code == 401
    assert unknown.json()["error"]["code"] == "unauthorized"


def test_logout_without_cookie_is_idempotent_and_clears_cookies(
    client: TestClient,
) -> None:
    response = client.post("/api/v1/auth/logout")

    assert response.status_code == 204
    lines = _set_cookie_lines(response)
    assert "max-age=0" in lines["dg_refresh"].lower()
    assert "max-age=0" in lines["dg_csrf"].lower()


def test_me_and_access_token_lifetime_and_invalid_tokens(
    client: TestClient, clock: FakeClock
) -> None:
    response = _register(client)
    access = response.json()["access_token"]
    user = response.json()["user"]
    client.cookies.clear()

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
    assert me.status_code == 200
    assert me.json() == {
        "actor_type": "companion",
        "session_stage": "full",
        "user": user,
        "profile": None,
    }

    assert client.get("/api/v1/auth/me").status_code == 401
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"}
        ).status_code
        == 401
    )
    tampered = access[:-1] + ("a" if access[-1] != "a" else "b")
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {tampered}"}
        ).status_code
        == 401
    )

    clock.now = FIXED_NOW + timedelta(seconds=899)
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"}
        ).status_code
        == 200
    )
    clock.now = FIXED_NOW + timedelta(seconds=900)
    expired = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"}
    )
    assert expired.status_code == 401
    assert expired.json()["error"]["code"] == "unauthorized"


def test_refresh_rotates_cookies_and_reuse_revokes_session(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
) -> None:
    registered = _register(client)
    access1 = registered.json()["access_token"]
    refresh1 = _cookie_value(registered, "dg_refresh")
    csrf1 = _cookie_value(registered, "dg_csrf")
    session_id = refresh1.split(".", 1)[0]
    client.cookies.clear()

    clock.advance(days=1)
    refreshed = _post_with_cookies(
        client,
        "/api/v1/auth/refresh",
        {"dg_refresh": refresh1, "dg_csrf": csrf1},
        csrf=csrf1,
    )

    assert refreshed.status_code == 200
    body = refreshed.json()
    assert body["actor_type"] == "companion"
    assert body["session_stage"] == "full"
    assert body["access_token"] != access1
    access2 = body["access_token"]
    refresh2 = _cookie_value(refreshed, "dg_refresh")
    csrf2 = _cookie_value(refreshed, "dg_csrf")
    assert refresh2 != refresh1
    assert csrf2 != csrf1
    assert refresh2.split(".", 1)[0] == session_id
    _assert_session_cookie_attrs(refreshed)

    sessions = _fetch_rows(
        database_url,
        "SELECT * FROM auth_sessions WHERE id = CAST(:sid AS uuid)",
        sid=session_id,
    )
    assert len(sessions) == 1
    session = sessions[0]
    assert session["refresh_token_hash"] == hash_token(refresh2)
    assert session["csrf_token_hash"] == hash_token(csrf2)
    assert session["expires_at"] == clock.now + timedelta(days=30)
    assert session["last_used_at"] == clock.now

    replay = _post_with_cookies(
        client,
        "/api/v1/auth/refresh",
        {"dg_refresh": refresh1, "dg_csrf": csrf1},
        csrf=csrf1,
    )
    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "session_revoked"
    sessions = _fetch_rows(
        database_url,
        "SELECT * FROM auth_sessions WHERE id = CAST(:sid AS uuid)",
        sid=session_id,
    )
    assert sessions[0]["revoked_at"] == clock.now
    assert sessions[0]["revoked_reason"] == "refresh_token_reuse"

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access2}"})
    assert me.status_code == 401
    after_revoke = _post_with_cookies(
        client,
        "/api/v1/auth/refresh",
        {"dg_refresh": refresh2, "dg_csrf": csrf2},
        csrf=csrf2,
    )
    assert after_revoke.status_code == 401
    assert after_revoke.json()["error"]["code"] == "session_revoked"


def test_refresh_csrf_and_missing_cookie_errors_do_not_rotate(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
) -> None:
    registered = _register(client)
    refresh = _cookie_value(registered, "dg_refresh")
    csrf = _cookie_value(registered, "dg_csrf")
    session_id = refresh.split(".", 1)[0]
    client.cookies.clear()

    missing = client.post("/api/v1/auth/refresh")
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "unauthorized"

    malformed = _post_with_cookies(
        client,
        "/api/v1/auth/refresh",
        {"dg_refresh": "not-a-token", "dg_csrf": csrf},
        csrf=csrf,
    )
    assert malformed.status_code == 401
    assert malformed.json()["error"]["code"] == "unauthorized"

    before = _fetch_rows(
        database_url,
        "SELECT refresh_token_hash, csrf_token_hash, expires_at FROM auth_sessions "
        "WHERE id = CAST(:sid AS uuid)",
        sid=session_id,
    )[0]

    for cookies, header in [
        ({"dg_refresh": refresh, "dg_csrf": csrf}, None),
        ({"dg_refresh": refresh, "dg_csrf": csrf}, "wrong-csrf"),
        ({"dg_refresh": refresh, "dg_csrf": "wrong-csrf"}, "wrong-csrf"),
    ]:
        response = _post_with_cookies(
            client,
            "/api/v1/auth/refresh",
            cookies,
            csrf=header,
        )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "csrf_failed"

    after = _fetch_rows(
        database_url,
        "SELECT refresh_token_hash, csrf_token_hash, expires_at FROM auth_sessions "
        "WHERE id = CAST(:sid AS uuid)",
        sid=session_id,
    )[0]
    assert after == before

    clock.advance(minutes=1)
    success = _post_with_cookies(
        client,
        "/api/v1/auth/refresh",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert success.status_code == 200


def test_refresh_expiry_boundaries(
    client: TestClient, clock: FakeClock, database_url: str
) -> None:
    registered = _register(client)
    refresh = _cookie_value(registered, "dg_refresh")
    csrf = _cookie_value(registered, "dg_csrf")
    client.cookies.clear()

    clock.now = FIXED_NOW + timedelta(days=30) - timedelta(seconds=1)
    first = _post_with_cookies(
        client,
        "/api/v1/auth/refresh",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert first.status_code == 200
    refresh2 = _cookie_value(first, "dg_refresh")
    csrf2 = _cookie_value(first, "dg_csrf")
    session_id = refresh2.split(".", 1)[0]

    clock.advance(days=30, seconds=1)
    expired = _post_with_cookies(
        client,
        "/api/v1/auth/refresh",
        {"dg_refresh": refresh2, "dg_csrf": csrf2},
        csrf=csrf2,
    )
    assert expired.status_code == 401
    assert expired.json()["error"]["code"] == "session_revoked"
    rows = _fetch_rows(
        database_url,
        "SELECT revoked_at FROM auth_sessions WHERE id = CAST(:sid AS uuid)",
        sid=session_id,
    )
    assert rows[0]["revoked_at"] is None


def test_logout_revokes_audits_clears_cookies_and_is_idempotent(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
) -> None:
    registered = _register(client)
    access = registered.json()["access_token"]
    user_id = registered.json()["user"]["id"]
    refresh = _cookie_value(registered, "dg_refresh")
    csrf = _cookie_value(registered, "dg_csrf")
    session_id = refresh.split(".", 1)[0]
    client.cookies.clear()

    response = _post_with_cookies(
        client,
        "/api/v1/auth/logout",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert response.status_code == 204
    assert response.content == b""
    lines = _set_cookie_lines(response)
    assert "max-age=0" in lines["dg_refresh"].lower()
    assert "path=/api/v1/auth" in lines["dg_refresh"].lower()
    assert "max-age=0" in lines["dg_csrf"].lower()
    assert "path=/" in lines["dg_csrf"].lower()

    sessions = _fetch_rows(
        database_url,
        "SELECT * FROM auth_sessions WHERE id = CAST(:sid AS uuid)",
        sid=session_id,
    )
    assert sessions[0]["revoked_at"] == clock.now
    assert sessions[0]["revoked_reason"] == "logout"
    audits = _fetch_rows(
        database_url,
        "SELECT * FROM audit_logs WHERE action = 'auth.logout'",
    )
    assert len(audits) == 1
    assert audits[0]["actor_type"] == "companion"
    assert str(audits[0]["actor_id"]) == user_id
    assert str(audits[0]["target_id"]) == session_id
    assert audits[0]["meta"] == {}
    assert refresh not in str(audits[0])
    assert csrf not in str(audits[0])

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
    assert me.status_code == 401
    refresh_after = _post_with_cookies(
        client,
        "/api/v1/auth/refresh",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert refresh_after.status_code == 401
    assert refresh_after.json()["error"]["code"] == "session_revoked"

    again = _post_with_cookies(
        client,
        "/api/v1/auth/logout",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert again.status_code == 204
    audits = _fetch_rows(
        database_url,
        "SELECT COUNT(*) AS n FROM audit_logs WHERE action = 'auth.logout'",
    )
    assert audits[0]["n"] == 1


def test_logout_requires_csrf_when_session_active(client: TestClient) -> None:
    registered = _register(client)
    refresh = _cookie_value(registered, "dg_refresh")
    csrf = _cookie_value(registered, "dg_csrf")
    client.cookies.clear()

    bad = _post_with_cookies(
        client,
        "/api/v1/auth/logout",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf="wrong-csrf",
    )
    assert bad.status_code == 403
    assert bad.json()["error"]["code"] == "csrf_failed"

    good = _post_with_cookies(
        client,
        "/api/v1/auth/logout",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert good.status_code == 204


def test_cookie_secure_flag_follows_settings(
    client: TestClient, override_settings: Any
) -> None:
    override_settings(cookie_secure=True)

    response = _register(client)

    assert response.status_code == 201
    lines = _set_cookie_lines(response)
    assert "; secure" in lines["dg_refresh"].lower()
    assert "; secure" in lines["dg_csrf"].lower()
    assert "httponly" in lines["dg_refresh"].lower()
    assert "httponly" not in lines["dg_csrf"].lower()


def test_no_public_password_reset_endpoint_or_schema(client: TestClient) -> None:
    for path in (
        "/api/v1/auth/password/reset",
        "/api/v1/auth/companion/password-reset",
        "/api/v1/auth/forgot-password",
    ):
        response = client.post(path, json={})
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"

    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    for path in openapi.json()["paths"]:
        assert "reset" not in path.lower()
