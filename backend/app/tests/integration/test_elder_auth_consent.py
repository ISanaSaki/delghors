import asyncio
import logging
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.v1.deps import get_now
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.security import create_access_token, hash_elder_login_code, hash_token
from app.main import app
from app.modules.auth.schemas import ElderRedeemRequest
from app.modules.auth.service import redeem_elder_code
from app.modules.care_profiles import login_codes as login_codes_module
from app.tests.integration.care_profile_test_utils import (
    FIXED_NOW,
    PASSWORD,
    FakeClock,
    bearer,
    execute_write,
    fetch_rows,
    insert_medication,
    insert_schedule,
    register_companion,
)

API = "/api/v1"
INVALID_CODE_MESSAGE = "کد ورود نامعتبر یا منقضی شده است."
CONSENT_PERMISSIONS = [
    "دیدن و ویرایش داروها، زمان‌ها، جعبه و نوبت‌ها",
    "دیدن مشخصات و تنظیمات پروفایل",
    "ساختن کد ورود برای دستگاه جدید",
]
CONSENT_NOTICE = (
    "تا وقتی اجازه ندهید، این پروفایل فعال نمی‌شود و یادآوری‌ها شروع نمی‌شوند."
)


@pytest.fixture()
def clock() -> Iterator[FakeClock]:
    fake = FakeClock()
    app.dependency_overrides[get_now] = lambda: fake.now
    yield fake
    app.dependency_overrides.pop(get_now, None)


@pytest.fixture()
def override_settings() -> Iterator[Any]:
    base = get_settings()

    def apply(**changes: Any) -> Settings:
        data = base.model_dump()
        data.update(changes)
        settings = Settings(_env_file=None, **data)
        app.dependency_overrides[get_settings] = lambda: settings
        return settings

    yield apply
    app.dependency_overrides.pop(get_settings, None)


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _set_cookie_lines(response: Any) -> dict[str, str]:
    lines: dict[str, str] = {}
    for line in response.headers.get_list("set-cookie"):
        name = line.split("=", 1)[0].strip()
        lines[name] = line
    return lines


def _cookie_value(response: Any, name: str) -> str:
    line = _set_cookie_lines(response)[name]
    return line.split(";", 1)[0].split("=", 1)[1]


def _assert_elder_session_cookies(response: Any) -> None:
    lines = _set_cookie_lines(response)
    refresh = lines["dg_refresh"].lower()
    csrf = lines["dg_csrf"].lower()
    assert "httponly" in refresh
    assert "samesite=lax" in refresh
    assert "path=/api/v1/auth" in refresh
    assert "max-age=31536000" in refresh
    assert "httponly" not in csrf
    assert "samesite=lax" in csrf
    assert "path=/" in csrf
    assert "max-age=31536000" in csrf


def _assert_cleared_cookies(response: Any) -> None:
    lines = _set_cookie_lines(response)
    assert "dg_refresh" in lines
    assert "dg_csrf" in lines
    for name, path in (("dg_refresh", "/api/v1/auth"), ("dg_csrf", "/")):
        line = lines[name].lower()
        assert "max-age=0" in line
        assert f"path={path}" in line
        value = line.split("=", 1)[1].split(";", 1)[0].strip().strip('"')
        assert value == ""


def _session_cookies(response: Any) -> tuple[str, str]:
    return (
        _cookie_value(response, "dg_refresh"),
        _cookie_value(response, "dg_csrf"),
    )


def _register(
    client: TestClient, *, username: str = "sara", display_name: str = "سارا"
) -> tuple[str, dict[str, Any]]:
    response = register_companion(client, username=username, display_name=display_name)
    assert response.status_code == 201, response.text
    client.cookies.clear()
    body = response.json()
    return body["access_token"], body["user"]


def _login(client: TestClient, *, username: str = "sara") -> str:
    response = client.post(
        f"{API}/auth/companion/login",
        json={"username": username, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    client.cookies.clear()
    return response.json()["access_token"]


def _create_draft(client: TestClient, token: str, **overrides: Any) -> dict[str, Any]:
    payload = {"elder_display_name": "مادر", **overrides}
    response = client.post(f"{API}/care-profiles", json=payload, headers=bearer(token))
    assert response.status_code == 201, response.text
    return response.json()


def _create_code(
    client: TestClient,
    token: str,
    profile_id: str,
    *,
    expected: int = 201,
) -> Any:
    response = client.post(
        f"{API}/care-profiles/{profile_id}/elder-login-codes",
        headers=bearer(token),
    )
    assert response.status_code == expected, response.text
    return response


def _redeem(
    client: TestClient,
    challenge_id: str,
    code: str,
    *,
    expected: int = 200,
) -> Any:
    response = client.post(
        f"{API}/auth/elder/redeem",
        json={"challenge_id": str(challenge_id), "code": code},
    )
    assert response.status_code == expected, response.text
    client.cookies.clear()
    return response


def _post_with_cookies(
    client: TestClient,
    path: str,
    cookies: dict[str, str],
    *,
    csrf: str | None = None,
    send_json: bool = False,
    json_body: Any = None,
) -> Any:
    client.cookies.clear()
    headers = {"Cookie": "; ".join(f"{key}={value}" for key, value in cookies.items())}
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    if send_json:
        return client.post(path, headers=headers, json=json_body)
    return client.post(path, headers=headers)


def _count(database_url: str, table: str, where: str = "", **params: Any) -> int:
    sql = f"SELECT COUNT(*) AS n FROM {table}"
    if where:
        sql += f" WHERE {where}"
    return int(fetch_rows(database_url, sql, **params)[0]["n"])


def _challenge_row(database_url: str, challenge_id: str) -> dict[str, Any]:
    rows = fetch_rows(
        database_url,
        "SELECT * FROM elder_login_challenges WHERE id = CAST(:id AS uuid)",
        id=challenge_id,
    )
    assert len(rows) == 1
    return rows[0]


def _session_rows(database_url: str, profile_id: str) -> list[dict[str, Any]]:
    return fetch_rows(
        database_url,
        "SELECT * FROM auth_sessions WHERE care_profile_id = CAST(:id AS uuid) "
        "ORDER BY created_at, id",
        id=profile_id,
    )


def _profile_audits(database_url: str, profile_id: str) -> list[dict[str, Any]]:
    return fetch_rows(
        database_url,
        "SELECT * FROM audit_logs WHERE care_profile_id = CAST(:id AS uuid) "
        "ORDER BY created_at, action, id",
        id=profile_id,
    )


def _audit_actions(database_url: str, profile_id: str) -> list[str]:
    return [row["action"] for row in _profile_audits(database_url, profile_id)]


def _assert_invalid_code(response: Any) -> str:
    assert response.status_code == 401, response.text
    error = response.json()["error"]
    assert error["code"] == "invalid_or_expired_code"
    assert error["message"] == INVALID_CODE_MESSAGE
    assert error["details"] is None
    return str(error["message"])


def test_create_elder_login_code_response_storage_audit_and_leading_zero(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(
        login_codes_module, "generate_elder_login_code", lambda: "004821"
    )
    token, user = _register(client)
    profile_id = _create_draft(client, token)["profile"]["id"]

    response = _create_code(client, token, profile_id)
    body = response.json()

    assert set(body) == {
        "challenge_id",
        "code",
        "expires_at",
        "login_url",
        "qr_payload",
    }
    assert body["code"] == "004821"
    challenge_id = body["challenge_id"]
    assert UUID(challenge_id).version == 4
    assert body["expires_at"] == _iso(FIXED_NOW + timedelta(minutes=5))
    expected_url = f"http://localhost:5173/elder/enter?c={challenge_id}"
    assert body["login_url"] == expected_url
    assert body["qr_payload"] == expected_url

    challenge = _challenge_row(database_url, challenge_id)
    settings = get_settings()
    assert challenge["code_hash"] == hash_elder_login_code(
        "004821", pepper=settings.login_code_pepper
    )
    assert challenge["code_hash"] != "004821"
    assert str(challenge["care_profile_id"]) == profile_id
    assert str(challenge["created_by_user_id"]) == user["id"]
    assert challenge["expires_at"] == FIXED_NOW + timedelta(minutes=5)
    assert challenge["attempts"] == 0
    assert challenge["consumed_at"] is None
    assert challenge["invalidated_at"] is None
    assert challenge["created_at"] == FIXED_NOW

    audits = fetch_rows(
        database_url,
        "SELECT * FROM audit_logs WHERE action = 'elder_login_code.created'",
    )
    assert len(audits) == 1
    audit = audits[0]
    assert audit["actor_type"] == "companion"
    assert str(audit["actor_id"]) == user["id"]
    assert str(audit["care_profile_id"]) == profile_id
    assert audit["target_type"] == "elder_login_challenge"
    assert str(audit["target_id"]) == challenge_id
    assert audit["meta"] == {}
    assert audit["created_at"] == FIXED_NOW
    assert "004821" not in str(audit)
    assert "004821" not in caplog.text


def test_create_login_code_access_errors_and_draft_expiry_purge(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        login_codes_module, "generate_elder_login_code", lambda: "004821"
    )
    token, _ = _register(client)
    other_token, _ = _register(client, username="ali", display_name="علی")
    draft = _create_draft(client, token)
    profile_id = draft["profile"]["id"]

    unknown = client.post(
        f"{API}/care-profiles/{uuid4()}/elder-login-codes",
        headers=bearer(token),
    )
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "not_found"

    inaccessible = client.post(
        f"{API}/care-profiles/{profile_id}/elder-login-codes",
        headers=bearer(other_token),
    )
    assert inaccessible.status_code == 404
    assert inaccessible.json()["error"]["code"] == "not_found"

    code = _create_code(client, token, profile_id).json()
    redeem = _redeem(client, code["challenge_id"], "004821")
    elder_token = redeem.json()["access_token"]
    elder_forbidden = client.post(
        f"{API}/care-profiles/{profile_id}/elder-login-codes",
        headers=bearer(elder_token),
    )
    assert elder_forbidden.status_code == 403
    assert elder_forbidden.json()["error"]["code"] == "forbidden"

    second_draft = _create_draft(client, token, elder_display_name="پدر")
    second_profile_id = second_draft["profile"]["id"]
    _create_code(client, token, second_profile_id)

    clock.advance(hours=168, seconds=1)
    fresh_token = _login(client)
    expired = client.post(
        f"{API}/care-profiles/{second_profile_id}/elder-login-codes",
        headers=bearer(fresh_token),
    )
    assert expired.status_code == 404
    assert expired.json()["error"]["code"] == "not_found"
    assert _count(database_url, "care_profiles") == 0
    assert _count(database_url, "elder_login_challenges") == 0
    assert _count(database_url, "auth_sessions", "actor_type = 'elder'") == 0
    assert _count(database_url, "audit_logs", "action = 'profile.draft_expired'") == 2

    me = client.get(f"{API}/auth/me", headers=bearer(elder_token))
    assert me.status_code == 401
    assert me.json()["error"]["code"] == "unauthorized"


def test_create_login_code_invalidates_previous_and_rate_limits_per_profile(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    override_settings: Any,
) -> None:
    override_settings(elder_login_code_rate_limit=2)
    token, _ = _register(client)
    first_profile = _create_draft(client, token)["profile"]["id"]
    second_profile = _create_draft(client, token, elder_display_name="پدر")["profile"][
        "id"
    ]

    first = _create_code(client, token, first_profile).json()
    second = _create_code(client, token, first_profile).json()
    other = _create_code(client, token, second_profile).json()
    assert other["challenge_id"] != second["challenge_id"]

    blocked = _create_code(client, token, first_profile, expected=429)
    error = blocked.json()["error"]
    assert error["code"] == "rate_limited"
    retry_after = int(blocked.headers["Retry-After"])
    assert 1 <= retry_after <= 900

    first_row = _challenge_row(database_url, first["challenge_id"])
    second_row = _challenge_row(database_url, second["challenge_id"])
    assert first_row["invalidated_at"] == FIXED_NOW
    assert second_row["invalidated_at"] is None
    assert second_row["consumed_at"] is None
    assert _count(database_url, "elder_login_challenges") == 3

    clock.advance(minutes=15, seconds=1)
    fresh_token = _login(client)
    third = _create_code(client, fresh_token, first_profile).json()
    second_after = _challenge_row(database_url, second["challenge_id"])
    third_row = _challenge_row(database_url, third["challenge_id"])
    assert second_after["invalidated_at"] == clock.now
    assert third_row["invalidated_at"] is None


def test_redeem_pending_session_response_cookies_storage_and_audit(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(
        login_codes_module, "generate_elder_login_code", lambda: "004821"
    )
    token, _ = _register(client)
    profile_id = _create_draft(client, token)["profile"]["id"]
    code = _create_code(client, token, profile_id).json()

    response = _redeem(client, code["challenge_id"], "004821")
    body = response.json()

    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 900
    assert body["actor_type"] == "elder"
    assert body["session_stage"] == "consent_pending"
    assert body["user"] is None
    assert body["profile"] == {
        "id": profile_id,
        "elder_display_name": "مادر",
        "status": "pending_activation",
    }
    assert body["access_token"]
    _assert_elder_session_cookies(response)
    refresh, csrf = _session_cookies(response)
    assert len(refresh) == 43
    assert "." not in refresh
    assert refresh != csrf

    challenge = _challenge_row(database_url, code["challenge_id"])
    assert challenge["consumed_at"] == FIXED_NOW
    assert challenge["attempts"] == 0
    assert challenge["invalidated_at"] is None

    sessions = _session_rows(database_url, profile_id)
    assert len(sessions) == 1
    session = sessions[0]
    session_id = str(session["id"])
    assert session["actor_type"] == "elder"
    assert session["user_id"] is None
    assert session["refresh_token_hash"] == hash_token(refresh)
    assert session["csrf_token_hash"] == hash_token(csrf)
    assert session["refresh_token_hash"] != refresh
    assert session["csrf_token_hash"] != csrf
    assert session["expires_at"] == FIXED_NOW + timedelta(days=365)
    assert session["last_used_at"] == FIXED_NOW
    assert session["created_at"] == FIXED_NOW
    assert session["revoked_at"] is None
    assert session["revoked_reason"] is None
    assert refresh not in str(session)
    assert csrf not in str(session)

    audits = _profile_audits(database_url, profile_id)
    actions = [row["action"] for row in audits]
    assert set(actions) == {
        "profile.draft_created",
        "elder_login_code.created",
        "elder_login.redeemed",
        "elder_session.created",
    }
    assert actions.count("elder_login.redeemed") == 1
    assert actions.count("elder_session.created") == 1
    login_audit = next(row for row in audits if row["action"] == "elder_login.redeemed")
    assert login_audit["actor_type"] == "elder"
    assert str(login_audit["actor_id"]) == session_id
    assert str(login_audit["care_profile_id"]) == profile_id
    assert login_audit["target_type"] == "elder_login_challenge"
    assert str(login_audit["target_id"]) == code["challenge_id"]
    created_audit = next(
        row for row in audits if row["action"] == "elder_session.created"
    )
    assert created_audit["actor_type"] == "elder"
    assert str(created_audit["actor_id"]) == session_id
    assert str(created_audit["care_profile_id"]) == profile_id
    assert created_audit["target_type"] == "auth_session"
    assert str(created_audit["target_id"]) == session_id
    for audit in audits:
        assert audit["meta"] == {}
        text = str(audit)
        assert "004821" not in text
        assert refresh not in text
        assert csrf not in text
    assert "004821" not in caplog.text
    assert refresh not in caplog.text
    assert csrf not in caplog.text


def test_redeem_invalid_cases_share_generic_error(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    codes = iter(["111111", "222222", "333333", "444444", "555555"])
    monkeypatch.setattr(
        login_codes_module, "generate_elder_login_code", lambda: next(codes)
    )
    token, _ = _register(client)
    profile_id = _create_draft(client, token)["profile"]["id"]
    messages: list[str] = []

    messages.append(
        _assert_invalid_code(_redeem(client, str(uuid4()), "12345", expected=401))
    )
    messages.append(
        _assert_invalid_code(
            client.post(
                f"{API}/auth/elder/redeem",
                json={"challenge_id": "not-a-uuid", "code": "000000"},
            )
        )
    )
    messages.append(
        _assert_invalid_code(_redeem(client, str(uuid4()), "000000", expected=401))
    )

    first_code = _create_code(client, token, profile_id).json()
    messages.append(
        _assert_invalid_code(
            _redeem(
                client,
                first_code["challenge_id"],
                "999999",
                expected=401,
            )
        )
    )
    first_row = _challenge_row(database_url, first_code["challenge_id"])
    assert first_row["attempts"] == 1
    assert first_row["consumed_at"] is None

    _redeem(client, first_code["challenge_id"], "111111")
    first_after = _challenge_row(database_url, first_code["challenge_id"])
    assert first_after["consumed_at"] == FIXED_NOW
    messages.append(
        _assert_invalid_code(
            _redeem(
                client,
                first_code["challenge_id"],
                "111111",
                expected=401,
            )
        )
    )

    second_code = _create_code(client, token, profile_id).json()
    third_code = _create_code(client, token, profile_id).json()
    messages.append(
        _assert_invalid_code(
            _redeem(
                client,
                second_code["challenge_id"],
                "222222",
                expected=401,
            )
        )
    )
    second_after = _challenge_row(database_url, second_code["challenge_id"])
    assert second_after["invalidated_at"] == FIXED_NOW

    fourth_code = _create_code(client, token, profile_id).json()
    clock.advance(minutes=5)
    messages.append(
        _assert_invalid_code(
            _redeem(
                client,
                fourth_code["challenge_id"],
                "444444",
                expected=401,
            )
        )
    )

    fifth_code = _create_code(client, token, profile_id).json()
    for _ in range(5):
        messages.append(
            _assert_invalid_code(
                _redeem(
                    client,
                    fifth_code["challenge_id"],
                    "000000",
                    expected=401,
                )
            )
        )
    fifth_row = _challenge_row(database_url, fifth_code["challenge_id"])
    assert fifth_row["attempts"] == 5
    assert fifth_row["consumed_at"] is None
    messages.append(
        _assert_invalid_code(
            _redeem(
                client,
                fifth_code["challenge_id"],
                "555555",
                expected=401,
            )
        )
    )
    fifth_after = _challenge_row(database_url, fifth_code["challenge_id"])
    assert fifth_after["attempts"] == 5
    assert fifth_after["consumed_at"] is None
    assert len(set(messages)) == 1
    assert third_code["code"] == "333333"


def test_redeem_expired_draft_returns_generic_error_and_purges(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        login_codes_module, "generate_elder_login_code", lambda: "123456"
    )
    token, _ = _register(client)
    profile_id = _create_draft(client, token)["profile"]["id"]
    code = _create_code(client, token, profile_id).json()

    clock.advance(hours=168, seconds=1)
    response = _redeem(client, code["challenge_id"], "123456", expected=401)

    _assert_invalid_code(response)
    assert _count(database_url, "care_profiles") == 0
    assert _count(database_url, "elder_login_challenges") == 0
    assert _count(database_url, "auth_sessions", "actor_type = 'elder'") == 0
    assert _count(database_url, "audit_logs", "action = 'profile.draft_expired'") == 1


def test_redeem_rate_limit_ten_per_five_minutes(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        login_codes_module, "generate_elder_login_code", lambda: "004821"
    )
    token, _ = _register(client)
    profile_id = _create_draft(client, token)["profile"]["id"]
    first_code = _create_code(client, token, profile_id).json()

    for _ in range(10):
        response = _redeem(client, str(uuid4()), "000000", expected=401)
        _assert_invalid_code(response)

    blocked = _redeem(client, first_code["challenge_id"], "004821", expected=429)
    assert blocked.json()["error"]["code"] == "rate_limited"
    retry_after = int(blocked.headers["Retry-After"])
    assert 1 <= retry_after <= 300
    first_row = _challenge_row(database_url, first_code["challenge_id"])
    assert first_row["consumed_at"] is None
    assert _count(database_url, "auth_sessions", "actor_type = 'elder'") == 0

    clock.advance(minutes=5, seconds=1)
    second_code = _create_code(client, token, profile_id).json()
    redeemed = _redeem(client, second_code["challenge_id"], "004821")
    assert redeemed.json()["actor_type"] == "elder"


def test_elder_session_sliding_stable_refresh_retry_and_expiry(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        login_codes_module, "generate_elder_login_code", lambda: "004821"
    )
    token, _ = _register(client)
    profile_id = _create_draft(client, token)["profile"]["id"]
    code = _create_code(client, token, profile_id).json()
    redeem = _redeem(client, code["challenge_id"], "004821")
    token1 = redeem.json()["access_token"]
    refresh, csrf = _session_cookies(redeem)
    session = _session_rows(database_url, profile_id)[0]
    session_id = session["id"]
    refresh_hash = session["refresh_token_hash"]
    csrf_hash = session["csrf_token_hash"]
    assert session["expires_at"] == FIXED_NOW + timedelta(days=365)
    assert session["last_used_at"] == FIXED_NOW

    clock.advance(minutes=10)
    me = client.get(f"{API}/auth/me", headers=bearer(token1))
    assert me.status_code == 200, me.text
    assert me.json()["session_stage"] == "consent_pending"
    session = _session_rows(database_url, profile_id)[0]
    assert session["last_used_at"] == FIXED_NOW + timedelta(minutes=10)
    assert session["expires_at"] == FIXED_NOW + timedelta(minutes=10, days=365)

    clock.advance(minutes=5, seconds=1)
    expired_access = client.get(f"{API}/auth/me", headers=bearer(token1))
    assert expired_access.status_code == 401
    assert expired_access.json()["error"]["code"] == "unauthorized"
    session = _session_rows(database_url, profile_id)[0]
    assert session["last_used_at"] == FIXED_NOW + timedelta(minutes=10)
    assert session["expires_at"] == FIXED_NOW + timedelta(minutes=10, days=365)

    refreshed = _post_with_cookies(
        client,
        f"{API}/auth/refresh",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert refreshed.status_code == 200, refreshed.text
    refreshed_body = refreshed.json()
    assert refreshed_body["actor_type"] == "elder"
    assert refreshed_body["session_stage"] == "consent_pending"
    assert refreshed_body["user"] is None
    assert refreshed_body["profile"]["status"] == "pending_activation"
    assert refreshed_body["access_token"] != token1
    _assert_elder_session_cookies(refreshed)
    assert _cookie_value(refreshed, "dg_refresh") == refresh
    assert _cookie_value(refreshed, "dg_csrf") == csrf
    session = _session_rows(database_url, profile_id)[0]
    assert session["expires_at"] == clock.now + timedelta(days=365)
    assert session["last_used_at"] == clock.now
    assert session["revoked_at"] is None
    assert session["refresh_token_hash"] == refresh_hash
    assert session["csrf_token_hash"] == csrf_hash

    clock.advance(minutes=1)
    retry = _post_with_cookies(
        client,
        f"{API}/auth/refresh",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert retry.status_code == 200, retry.text
    assert retry.json()["access_token"] != refreshed_body["access_token"]
    _assert_elder_session_cookies(retry)
    assert _cookie_value(retry, "dg_refresh") == refresh
    assert _cookie_value(retry, "dg_csrf") == csrf
    finite_session = _session_rows(database_url, profile_id)[0]
    assert finite_session["revoked_at"] is None
    assert finite_session["expires_at"] == clock.now + timedelta(days=365)
    assert finite_session["last_used_at"] == clock.now
    assert finite_session["refresh_token_hash"] == refresh_hash
    assert finite_session["csrf_token_hash"] == csrf_hash

    last_ok = clock.now
    clock.advance(minutes=1)
    csrf_failure = _post_with_cookies(
        client,
        f"{API}/auth/refresh",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf="wrong-csrf",
    )
    assert csrf_failure.status_code == 403
    assert csrf_failure.json()["error"]["code"] == "csrf_failed"
    session = _session_rows(database_url, profile_id)[0]
    assert session["last_used_at"] == last_ok
    assert session["expires_at"] == last_ok + timedelta(days=365)
    assert session["revoked_at"] is None

    accept = client.post(
        f"{API}/elder/consent",
        json={"decision": "accept"},
        headers=bearer(retry.json()["access_token"]),
    )
    assert accept.status_code == 200, accept.text
    session = _session_rows(database_url, profile_id)[0]
    active_since = clock.now
    assert session["last_used_at"] == active_since
    assert session["expires_at"] == active_since + timedelta(days=365)

    clock.now = active_since + timedelta(days=365, seconds=1)
    expired_refresh = _post_with_cookies(
        client,
        f"{API}/auth/refresh",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert expired_refresh.status_code == 401
    assert expired_refresh.json()["error"]["code"] == "session_revoked"
    assert _session_rows(database_url, profile_id)[0]["id"] == session_id


def test_pending_session_scope_consent_get_and_logout(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        login_codes_module, "generate_elder_login_code", lambda: "004821"
    )
    token, user = _register(client)
    draft = _create_draft(client, token)
    profile_id = draft["profile"]["id"]
    code = _create_code(client, token, profile_id).json()
    redeem = _redeem(client, code["challenge_id"], "004821")
    elder_token = redeem.json()["access_token"]
    refresh, csrf = _session_cookies(redeem)
    session_id = _session_rows(database_url, profile_id)[0]["id"]

    me = client.get(f"{API}/auth/me", headers=bearer(elder_token))
    assert me.status_code == 200
    assert me.json() == {
        "actor_type": "elder",
        "session_stage": "consent_pending",
        "user": None,
        "profile": {
            "id": profile_id,
            "elder_display_name": "مادر",
            "status": "pending_activation",
        },
    }

    consent = client.get(f"{API}/elder/consent", headers=bearer(elder_token))
    assert consent.status_code == 200, consent.text
    assert consent.json() == {
        "profile": {"id": profile_id, "elder_display_name": "مادر"},
        "companion": {
            "id": user["id"],
            "username": "sara",
            "display_name": "سارا",
        },
        "requested_role": "manager",
        "permissions": CONSENT_PERMISSIONS,
        "notice": CONSENT_NOTICE,
    }

    detail = client.get(
        f"{API}/care-profiles/{profile_id}", headers=bearer(elder_token)
    )
    assert detail.status_code == 409
    assert detail.json()["error"]["code"] == "profile_not_active"

    patch = client.patch(
        f"{API}/care-profiles/{profile_id}",
        json={"dose_window_minutes": 90},
        headers=bearer(elder_token),
    )
    assert patch.status_code == 409
    assert patch.json()["error"]["code"] == "profile_not_active"

    list_profiles = client.get(f"{API}/care-profiles", headers=bearer(elder_token))
    assert list_profiles.status_code == 403
    assert list_profiles.json()["error"]["code"] == "forbidden"

    create_profile = client.post(
        f"{API}/care-profiles",
        json={"elder_display_name": "کسی"},
        headers=bearer(elder_token),
    )
    assert create_profile.status_code == 403
    assert create_profile.json()["error"]["code"] == "forbidden"

    code_denied = client.post(
        f"{API}/care-profiles/{profile_id}/elder-login-codes",
        headers=bearer(elder_token),
    )
    assert code_denied.status_code == 403
    assert code_denied.json()["error"]["code"] == "forbidden"

    companion_get = client.get(f"{API}/elder/consent", headers=bearer(token))
    assert companion_get.status_code == 403
    assert companion_get.json()["error"]["code"] == "forbidden"
    companion_post = client.post(
        f"{API}/elder/consent",
        json={"decision": "accept"},
        headers=bearer(token),
    )
    assert companion_post.status_code == 403
    assert companion_post.json()["error"]["code"] == "forbidden"

    client.cookies.clear()
    missing_auth = client.get(f"{API}/elder/consent")
    assert missing_auth.status_code == 401
    assert missing_auth.json()["error"]["code"] == "unauthorized"

    invalid_decision = client.post(
        f"{API}/elder/consent",
        json={"decision": "maybe"},
        headers=bearer(elder_token),
    )
    assert invalid_decision.status_code == 422
    error = invalid_decision.json()["error"]
    assert error["code"] == "validation_error"
    assert any(item["field"] == "decision" for item in error["details"])
    stored = fetch_rows(
        database_url,
        "SELECT status FROM care_profiles WHERE id = CAST(:id AS uuid)",
        id=profile_id,
    )[0]
    assert stored["status"] == "pending_activation"
    assert "consent.granted" not in _audit_actions(database_url, profile_id)
    assert "profile.activated" not in _audit_actions(database_url, profile_id)

    logout = _post_with_cookies(
        client,
        f"{API}/auth/logout",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert logout.status_code == 204
    _assert_cleared_cookies(logout)
    session = _session_rows(database_url, profile_id)[0]
    assert session["revoked_at"] == FIXED_NOW
    assert session["revoked_reason"] == "logout"
    audit = fetch_rows(
        database_url,
        "SELECT * FROM audit_logs WHERE action = 'auth.logout'",
    )
    assert len(audit) == 1
    assert audit[0]["actor_type"] == "elder"
    assert str(audit[0]["actor_id"]) == str(session_id)
    assert str(audit[0]["care_profile_id"]) == profile_id
    assert audit[0]["target_type"] == "auth_session"
    assert str(audit[0]["target_id"]) == str(session_id)
    assert audit[0]["meta"] == {}

    refresh_after = _post_with_cookies(
        client,
        f"{API}/auth/refresh",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert refresh_after.status_code == 401
    assert refresh_after.json()["error"]["code"] == "session_revoked"
    me_after = client.get(f"{API}/auth/me", headers=bearer(elder_token))
    assert me_after.status_code == 401
    assert me_after.json()["error"]["code"] == "unauthorized"


def test_consent_accept_activates_profile_generates_after_now_and_audits(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        login_codes_module, "generate_elder_login_code", lambda: "004821"
    )
    token, user = _register(client)
    draft = _create_draft(client, token)
    profile_id = draft["profile"]["id"]
    link_id = draft["access"]["link_id"]

    med_id = insert_medication(database_url, profile_id, name="قرص فشار")
    insert_schedule(
        database_url,
        med_id,
        times=["13:30"],
        start_date=date(2026, 12, 28),
    )
    execute_write(
        database_url,
        "UPDATE pill_boxes SET layout_ack_required = true, "
        "layout_changed_at = :at, layout_acknowledged_at = :at, "
        "layout_acknowledged_by_type = 'companion', "
        "layout_acknowledged_by_id = CAST(:uid AS uuid) "
        "WHERE care_profile_id = CAST(:pid AS uuid)",
        at=FIXED_NOW,
        uid=user["id"],
        pid=profile_id,
    )

    code = _create_code(client, token, profile_id).json()
    redeem = _redeem(client, code["challenge_id"], "004821")
    elder_token = redeem.json()["access_token"]
    refresh, csrf = _session_cookies(redeem)
    session_id = _session_rows(database_url, profile_id)[0]["id"]

    accept = client.post(
        f"{API}/elder/consent",
        json={"decision": "accept"},
        headers=bearer(elder_token),
    )
    assert accept.status_code == 200, accept.text
    assert accept.json() == {
        "decision": "accept",
        "profile": {
            "id": profile_id,
            "elder_display_name": "مادر",
            "timezone": "Asia/Tehran",
            "dose_window_minutes": 60,
            "snooze_minutes": 15,
            "status": "active",
            "setup_expires_at": None,
            "activated_at": _iso(FIXED_NOW),
            "has_active_manager": True,
            "no_manager_warning": False,
            "created_at": _iso(FIXED_NOW),
            "updated_at": _iso(FIXED_NOW),
        },
    }

    profile_row = fetch_rows(
        database_url,
        "SELECT * FROM care_profiles WHERE id = CAST(:id AS uuid)",
        id=profile_id,
    )[0]
    assert profile_row["status"] == "active"
    assert profile_row["setup_expires_at"] is None
    assert profile_row["activated_at"] == FIXED_NOW
    assert profile_row["dose_generated_through"] == FIXED_NOW
    link_row = fetch_rows(
        database_url,
        "SELECT * FROM companion_links WHERE id = CAST(:id AS uuid)",
        id=link_id,
    )[0]
    assert link_row["status"] == "active"
    assert link_row["role"] == "manager"
    assert link_row["is_creator"] is True
    assert link_row["consent_granted_at"] == FIXED_NOW
    assert link_row["consent_revoked_at"] is None
    box_row = fetch_rows(
        database_url,
        "SELECT * FROM pill_boxes WHERE care_profile_id = CAST(:id AS uuid)",
        id=profile_id,
    )[0]
    assert box_row["layout_ack_required"] is False
    assert box_row["layout_changed_at"] is None
    assert box_row["layout_acknowledged_at"] is None
    assert box_row["layout_acknowledged_by_type"] is None
    assert box_row["layout_acknowledged_by_id"] is None

    events = fetch_rows(
        database_url,
        "SELECT scheduled_at, status FROM dose_events "
        "WHERE care_profile_id = CAST(:id AS uuid) ORDER BY scheduled_at",
        id=profile_id,
    )
    expected_first = datetime(2026, 12, 29, 10, 0, tzinfo=UTC)
    assert len(events) == 7
    assert [row["scheduled_at"] for row in events] == [
        expected_first + timedelta(days=day) for day in range(7)
    ]
    assert all(row["scheduled_at"] > FIXED_NOW for row in events)
    assert all(row["status"] == "scheduled" for row in events)

    audits = _profile_audits(database_url, profile_id)
    actions = [row["action"] for row in audits]
    assert actions.count("consent.granted") == 1
    assert actions.count("profile.activated") == 1
    assert "profile.setup_rejected" not in actions
    consent_audit = next(row for row in audits if row["action"] == "consent.granted")
    assert consent_audit["actor_type"] == "elder"
    assert str(consent_audit["actor_id"]) == str(session_id)
    assert str(consent_audit["care_profile_id"]) == profile_id
    assert consent_audit["target_type"] == "companion_link"
    assert consent_audit["target_id"] == UUID(link_id)
    activated_audit = next(
        row for row in audits if row["action"] == "profile.activated"
    )
    assert activated_audit["actor_type"] == "elder"
    assert str(activated_audit["actor_id"]) == str(session_id)
    assert str(activated_audit["care_profile_id"]) == profile_id
    assert activated_audit["target_type"] == "care_profile"
    assert str(activated_audit["target_id"]) == profile_id
    assert consent_audit["meta"] == {}
    assert activated_audit["meta"] == {}

    me = client.get(f"{API}/auth/me", headers=bearer(elder_token))
    assert me.status_code == 200
    assert me.json()["session_stage"] == "full"
    assert me.json()["profile"]["status"] == "active"

    for method, payload in (
        ("get", None),
        ("post", {"decision": "accept"}),
        ("post", {"decision": "reject"}),
    ):
        if method == "get":
            resolved = client.get(f"{API}/elder/consent", headers=bearer(elder_token))
        else:
            resolved = client.post(
                f"{API}/elder/consent",
                json=payload,
                headers=bearer(elder_token),
            )
        assert resolved.status_code == 409, resolved.text
        assert resolved.json()["error"]["code"] == "consent_already_resolved"

    companion_get = client.get(f"{API}/elder/consent", headers=bearer(token))
    assert companion_get.status_code == 403
    assert companion_get.json()["error"]["code"] == "forbidden"
    companion_post = client.post(
        f"{API}/elder/consent",
        json={"decision": "accept"},
        headers=bearer(token),
    )
    assert companion_post.status_code == 403
    assert companion_post.json()["error"]["code"] == "forbidden"

    refreshed = _post_with_cookies(
        client,
        f"{API}/auth/refresh",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["session_stage"] == "full"
    assert refreshed.json()["actor_type"] == "elder"
    assert refreshed.json()["profile"]["status"] == "active"
    _assert_elder_session_cookies(refreshed)
    assert _cookie_value(refreshed, "dg_refresh") == refresh
    assert _cookie_value(refreshed, "dg_csrf") == csrf

    active_code = _create_code(client, token, profile_id)
    assert active_code.status_code == 201
    execute_write(
        database_url,
        "UPDATE companion_links SET role = 'viewer' WHERE id = CAST(:id AS uuid)",
        id=link_id,
    )
    viewer_denied = _create_code(client, token, profile_id, expected=403)
    assert viewer_denied.json()["error"]["code"] == "forbidden"


def test_consent_reject_hard_deletes_draft_revokes_session_and_audits(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        login_codes_module, "generate_elder_login_code", lambda: "004821"
    )
    token, _ = _register(client)
    draft = _create_draft(client, token)
    profile_id = draft["profile"]["id"]
    med_id = insert_medication(database_url, profile_id)
    insert_schedule(
        database_url,
        med_id,
        times=["08:00"],
        start_date=date(2026, 12, 28),
    )
    code = _create_code(client, token, profile_id).json()
    redeem = _redeem(client, code["challenge_id"], "004821")
    elder_token = redeem.json()["access_token"]
    refresh, csrf = _session_cookies(redeem)
    session_id = _session_rows(database_url, profile_id)[0]["id"]

    reject = client.post(
        f"{API}/elder/consent",
        json={"decision": "reject"},
        headers=bearer(elder_token),
    )
    assert reject.status_code == 200, reject.text
    assert reject.json() == {"decision": "reject"}
    _assert_cleared_cookies(reject)

    for table in (
        "care_profiles",
        "companion_links",
        "pill_boxes",
        "medications",
        "schedules",
        "dose_events",
        "appointments",
        "elder_login_challenges",
    ):
        assert _count(database_url, table) == 0, table
    assert _count(database_url, "auth_sessions", "actor_type = 'elder'") == 0
    assert _count(database_url, "auth_sessions", "actor_type = 'companion'") == 1

    audits = _profile_audits(database_url, profile_id)
    actions = [row["action"] for row in audits]
    assert "profile.setup_rejected" in actions
    assert actions.count("profile.setup_rejected") == 1
    assert "consent.granted" not in actions
    assert "profile.activated" not in actions
    rejected_audit = next(
        row for row in audits if row["action"] == "profile.setup_rejected"
    )
    assert rejected_audit["actor_type"] == "elder"
    assert str(rejected_audit["actor_id"]) == str(session_id)
    assert str(rejected_audit["care_profile_id"]) == profile_id
    assert rejected_audit["target_type"] is None
    assert rejected_audit["target_id"] is None
    assert rejected_audit["meta"] == {}
    assert rejected_audit["created_at"] == FIXED_NOW
    text = str(rejected_audit)
    assert "مادر" not in text
    assert "004821" not in text
    assert refresh not in text
    assert csrf not in text

    me = client.get(f"{API}/auth/me", headers=bearer(elder_token))
    assert me.status_code == 401
    assert me.json()["error"]["code"] == "unauthorized"
    refresh_after = _post_with_cookies(
        client,
        f"{API}/auth/refresh",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert refresh_after.status_code == 401
    assert refresh_after.json()["error"]["code"] in {
        "unauthorized",
        "session_revoked",
    }


def test_redeem_active_profile_revokes_previous_session_and_audits_replacement(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    codes = iter(["111111", "222222"])
    monkeypatch.setattr(
        login_codes_module, "generate_elder_login_code", lambda: next(codes)
    )
    token, _ = _register(client)
    profile_id = _create_draft(client, token)["profile"]["id"]

    first_code = _create_code(client, token, profile_id).json()
    first_redeem = _redeem(client, first_code["challenge_id"], "111111")
    assert first_redeem.json()["session_stage"] == "consent_pending"
    old_token = first_redeem.json()["access_token"]
    old_refresh, old_csrf = _session_cookies(first_redeem)
    old_session_id = _session_rows(database_url, profile_id)[0]["id"]

    accept = client.post(
        f"{API}/elder/consent",
        json={"decision": "accept"},
        headers=bearer(old_token),
    )
    assert accept.status_code == 200, accept.text
    clock.advance(minutes=1)

    second_code = _create_code(client, token, profile_id).json()
    second_redeem = _redeem(client, second_code["challenge_id"], "222222")
    body = second_redeem.json()
    assert body["actor_type"] == "elder"
    assert body["session_stage"] == "full"
    assert body["user"] is None
    assert body["profile"] == {
        "id": profile_id,
        "elder_display_name": "مادر",
        "status": "active",
    }
    new_refresh, new_csrf = _session_cookies(second_redeem)
    assert new_refresh != old_refresh
    assert new_csrf != old_csrf
    _assert_elder_session_cookies(second_redeem)

    sessions = _session_rows(database_url, profile_id)
    assert len(sessions) == 2
    old_row = next(row for row in sessions if row["id"] == old_session_id)
    new_row = next(row for row in sessions if row["id"] != old_session_id)
    assert old_row["revoked_at"] == clock.now
    assert old_row["revoked_reason"] == "replaced"
    assert new_row["revoked_at"] is None
    assert new_row["revoked_reason"] is None
    assert new_row["expires_at"] == clock.now + timedelta(days=365)
    assert new_row["last_used_at"] == clock.now
    assert new_row["refresh_token_hash"] == hash_token(new_refresh)
    assert new_row["csrf_token_hash"] == hash_token(new_csrf)

    old_me = client.get(f"{API}/auth/me", headers=bearer(old_token))
    assert old_me.status_code == 401
    assert old_me.json()["error"]["code"] == "unauthorized"
    old_refresh_resp = _post_with_cookies(
        client,
        f"{API}/auth/refresh",
        {"dg_refresh": old_refresh, "dg_csrf": old_csrf},
        csrf=old_csrf,
    )
    assert old_refresh_resp.status_code == 401
    assert old_refresh_resp.json()["error"]["code"] == "session_revoked"
    new_me = client.get(f"{API}/auth/me", headers=bearer(body["access_token"]))
    assert new_me.status_code == 200
    assert new_me.json()["session_stage"] == "full"

    audits = _profile_audits(database_url, profile_id)
    replaced = [row for row in audits if row["action"] == "elder_session.replaced"]
    assert len(replaced) == 1
    assert replaced[0]["actor_type"] == "elder"
    assert str(replaced[0]["actor_id"]) == str(new_row["id"])
    assert str(replaced[0]["care_profile_id"]) == profile_id
    assert replaced[0]["target_type"] == "auth_session"
    assert str(replaced[0]["target_id"]) == str(old_session_id)
    assert replaced[0]["meta"] == {}
    actions = [row["action"] for row in audits]
    assert actions.count("elder_login.redeemed") == 2
    assert actions.count("elder_session.created") == 2
    for audit in audits:
        text = str(audit)
        assert "111111" not in text
        assert "222222" not in text
        assert old_refresh not in text
        assert old_csrf not in text
        assert new_refresh not in text
        assert new_csrf not in text


def test_concurrent_redeem_creates_single_session(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        login_codes_module, "generate_elder_login_code", lambda: "004821"
    )
    token, _ = _register(client)
    profile_id = _create_draft(client, token)["profile"]["id"]
    code = _create_code(client, token, profile_id).json()
    payload = ElderRedeemRequest(challenge_id=code["challenge_id"], code="004821")
    settings = get_settings()
    now = clock.now

    async def race() -> list[tuple[str, Any]]:
        engine = create_async_engine(database_url)
        session_factory = async_sessionmaker(engine, expire_on_commit=False)
        try:

            async def run_one() -> tuple[str, Any]:
                async with session_factory() as session:
                    try:
                        issued = await redeem_elder_code(
                            session,
                            payload,
                            ip="198.51.100.10",
                            now=now,
                            settings=settings,
                        )
                        return ("ok", issued)
                    except AppError as exc:
                        return ("error", (exc.status_code, exc.code))

            return list(await asyncio.gather(run_one(), run_one()))
        finally:
            await engine.dispose()

    results = asyncio.run(race())
    successes = [result for result in results if result[0] == "ok"]
    errors = [result for result in results if result[0] == "error"]
    assert len(successes) == 1
    assert len(errors) == 1
    assert errors[0][1] == (401, "invalid_or_expired_code")
    issued = successes[0][1]
    assert issued.response.actor_type == "elder"
    assert issued.response.session_stage == "consent_pending"

    sessions = _session_rows(database_url, profile_id)
    assert len(sessions) == 1
    assert sessions[0]["revoked_at"] is None
    assert sessions[0]["refresh_token_hash"] == hash_token(issued.refresh_token)
    assert _challenge_row(database_url, code["challenge_id"])["consumed_at"] == now
    audits = _profile_audits(database_url, profile_id)
    actions = [row["action"] for row in audits]
    assert actions.count("elder_login.redeemed") == 1
    assert actions.count("elder_session.created") == 1
    assert actions.count("elder_session.replaced") == 0


def test_active_elder_logout_with_active_manager_needs_no_flag(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        login_codes_module, "generate_elder_login_code", lambda: "004821"
    )
    token, _ = _register(client)
    profile_id = _create_draft(client, token)["profile"]["id"]
    code = _create_code(client, token, profile_id).json()
    redeem = _redeem(client, code["challenge_id"], "004821")
    elder_token = redeem.json()["access_token"]
    refresh, csrf = _session_cookies(redeem)
    session_id = _session_rows(database_url, profile_id)[0]["id"]
    accept = client.post(
        f"{API}/elder/consent",
        json={"decision": "accept"},
        headers=bearer(elder_token),
    )
    assert accept.status_code == 200, accept.text

    logout = _post_with_cookies(
        client,
        f"{API}/auth/logout",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert logout.status_code == 204
    _assert_cleared_cookies(logout)
    session = _session_rows(database_url, profile_id)[0]
    assert session["revoked_at"] == FIXED_NOW
    assert session["revoked_reason"] == "logout"

    audits = fetch_rows(
        database_url,
        "SELECT * FROM audit_logs WHERE action = 'auth.logout'",
    )
    assert len(audits) == 1
    assert audits[0]["actor_type"] == "elder"
    assert str(audits[0]["actor_id"]) == str(session_id)
    assert str(audits[0]["care_profile_id"]) == profile_id
    assert audits[0]["target_type"] == "auth_session"
    assert str(audits[0]["target_id"]) == str(session_id)
    assert audits[0]["meta"] == {}

    refresh_after = _post_with_cookies(
        client,
        f"{API}/auth/refresh",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert refresh_after.status_code == 401
    assert refresh_after.json()["error"]["code"] == "session_revoked"
    me = client.get(f"{API}/auth/me", headers=bearer(elder_token))
    assert me.status_code == 401

    again = _post_with_cookies(
        client,
        f"{API}/auth/logout",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert again.status_code == 204
    _assert_cleared_cookies(again)
    assert _count(database_url, "audit_logs", "action = 'auth.logout'") == 1


def test_logout_guard_when_no_active_manager(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        login_codes_module, "generate_elder_login_code", lambda: "004821"
    )
    token, _ = _register(client)
    profile_id = _create_draft(client, token)["profile"]["id"]
    code = _create_code(client, token, profile_id).json()
    redeem = _redeem(client, code["challenge_id"], "004821")
    elder_token = redeem.json()["access_token"]
    refresh, csrf = _session_cookies(redeem)
    session_id = _session_rows(database_url, profile_id)[0]["id"]
    accept = client.post(
        f"{API}/elder/consent",
        json={"decision": "accept"},
        headers=bearer(elder_token),
    )
    assert accept.status_code == 200, accept.text
    execute_write(
        database_url,
        "UPDATE companion_links SET status = 'revoked', "
        "consent_revoked_at = :at WHERE care_profile_id = CAST(:pid AS uuid)",
        at=FIXED_NOW,
        pid=profile_id,
    )

    detail = client.get(
        f"{API}/care-profiles/{profile_id}", headers=bearer(elder_token)
    )
    assert detail.status_code == 200
    profile = detail.json()["profile"]
    assert profile["has_active_manager"] is False
    assert profile["no_manager_warning"] is True

    blocked = _post_with_cookies(
        client,
        f"{API}/auth/logout",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert blocked.status_code == 409
    error = blocked.json()["error"]
    assert error["code"] == "logout_confirmation_required"
    assert error["details"] is None
    assert "همراه" in error["message"]
    assert _set_cookie_lines(blocked) == {}
    session = _session_rows(database_url, profile_id)[0]
    assert session["revoked_at"] is None
    assert _count(database_url, "audit_logs", "action = 'auth.logout'") == 0

    blocked_false = _post_with_cookies(
        client,
        f"{API}/auth/logout",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
        send_json=True,
        json_body={"confirm_no_manager": False},
    )
    assert blocked_false.status_code == 409
    assert blocked_false.json()["error"]["code"] == "logout_confirmation_required"
    assert _session_rows(database_url, profile_id)[0]["revoked_at"] is None
    assert _count(database_url, "audit_logs", "action = 'auth.logout'") == 0

    still_valid = _post_with_cookies(
        client,
        f"{API}/auth/refresh",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert still_valid.status_code == 200, still_valid.text
    assert _cookie_value(still_valid, "dg_refresh") == refresh
    assert _session_rows(database_url, profile_id)[0]["revoked_at"] is None

    confirmed = _post_with_cookies(
        client,
        f"{API}/auth/logout",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
        send_json=True,
        json_body={"confirm_no_manager": True},
    )
    assert confirmed.status_code == 204
    _assert_cleared_cookies(confirmed)
    session = _session_rows(database_url, profile_id)[0]
    assert session["revoked_at"] == clock.now
    assert session["revoked_reason"] == "logout"
    audits = fetch_rows(
        database_url,
        "SELECT * FROM audit_logs WHERE action = 'auth.logout'",
    )
    assert len(audits) == 1
    assert audits[0]["actor_type"] == "elder"
    assert str(audits[0]["actor_id"]) == str(session_id)
    assert str(audits[0]["care_profile_id"]) == profile_id
    assert audits[0]["meta"] == {}

    refresh_after = _post_with_cookies(
        client,
        f"{API}/auth/refresh",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert refresh_after.status_code == 401
    assert refresh_after.json()["error"]["code"] == "session_revoked"
    me_after = client.get(f"{API}/auth/me", headers=bearer(elder_token))
    assert me_after.status_code == 401


def test_pending_me_and_refresh_purge_expired_draft_at_expiry(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        login_codes_module, "generate_elder_login_code", lambda: "004821"
    )
    token, _ = _register(client)
    expires_at = FIXED_NOW + timedelta(hours=168)

    me_profile_id = _create_draft(client, token)["profile"]["id"]
    me_code = _create_code(client, token, me_profile_id).json()
    _redeem(client, me_code["challenge_id"], "004821")
    me_session_id = _session_rows(database_url, me_profile_id)[0]["id"]

    clock.now = FIXED_NOW + timedelta(hours=1)
    fresh_companion = _login(client)
    refresh_profile_id = _create_draft(
        client, fresh_companion, elder_display_name="پدر"
    )["profile"]["id"]
    refresh_code = _create_code(client, fresh_companion, refresh_profile_id).json()
    refresh_redeem = _redeem(client, refresh_code["challenge_id"], "004821")
    refresh, csrf = _session_cookies(refresh_redeem)

    clock.now = expires_at
    fresh_access = create_access_token(
        session_id=me_session_id,
        actor_type="elder",
        now=clock.now,
        ttl_seconds=900,
        secret_key=get_settings().secret_key,
    )
    me = client.get(f"{API}/auth/me", headers=bearer(fresh_access))
    assert me.status_code == 401
    assert me.json()["error"]["code"] == "unauthorized"
    assert (
        _count(
            database_url,
            "care_profiles",
            "id = CAST(:id AS uuid)",
            id=me_profile_id,
        )
        == 0
    )
    assert (
        _count(
            database_url,
            "care_profiles",
            "id = CAST(:id AS uuid)",
            id=refresh_profile_id,
        )
        == 1
    )

    clock.now = expires_at + timedelta(hours=1)
    refreshed = _post_with_cookies(
        client,
        f"{API}/auth/refresh",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert refreshed.status_code == 401
    assert refreshed.json()["error"]["code"] == "unauthorized"
    assert _count(database_url, "care_profiles") == 0
    assert _count(database_url, "elder_login_challenges") == 0
    assert _count(database_url, "auth_sessions", "actor_type = 'elder'") == 0
    expired_audits = fetch_rows(
        database_url,
        "SELECT care_profile_id FROM audit_logs "
        "WHERE action = 'profile.draft_expired' ORDER BY care_profile_id",
    )
    assert {str(row["care_profile_id"]) for row in expired_audits} == {
        me_profile_id,
        refresh_profile_id,
    }


def test_elder_sliding_expiry_never_moves_backwards(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        login_codes_module, "generate_elder_login_code", lambda: "004821"
    )
    token, _ = _register(client)
    profile_id = _create_draft(client, token)["profile"]["id"]
    code = _create_code(client, token, profile_id).json()
    redeem = _redeem(client, code["challenge_id"], "004821")
    refresh, csrf = _session_cookies(redeem)
    accept = client.post(
        f"{API}/elder/consent",
        json={"decision": "accept"},
        headers=bearer(redeem.json()["access_token"]),
    )
    assert accept.status_code == 200, accept.text

    clock.now = FIXED_NOW + timedelta(days=10)
    later = _post_with_cookies(
        client,
        f"{API}/auth/refresh",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert later.status_code == 200, later.text
    session = _session_rows(database_url, profile_id)[0]
    assert session["last_used_at"] == clock.now
    assert session["expires_at"] == clock.now + timedelta(days=365)

    clock.now = FIXED_NOW + timedelta(days=1)
    earlier = _post_with_cookies(
        client,
        f"{API}/auth/refresh",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert earlier.status_code == 200, earlier.text
    session = _session_rows(database_url, profile_id)[0]
    assert session["last_used_at"] == FIXED_NOW + timedelta(days=10)
    assert session["expires_at"] == FIXED_NOW + timedelta(days=375)
    assert session["revoked_at"] is None


def test_openapi_lists_elder_auth_and_consent_endpoints(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "post" in paths["/api/v1/auth/elder/redeem"]
    assert "post" in paths["/api/v1/care-profiles/{profile_id}/elder-login-codes"]
    assert "get" in paths["/api/v1/elder/consent"]
    assert "post" in paths["/api/v1/elder/consent"]
