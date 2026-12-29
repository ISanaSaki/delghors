from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.v1.deps import get_now
from app.main import app
from app.modules.care_profiles import login_codes as login_codes_module
from app.tests.integration.care_profile_test_utils import (
    FIXED_NOW,
    FakeClock,
    bearer,
    execute_write,
    fetch_rows,
    insert_medication,
    register_companion,
)

API = "/api/v1"
CODE = "482913"


@pytest.fixture()
def clock() -> Iterator[FakeClock]:
    fake = FakeClock()
    app.dependency_overrides[get_now] = lambda: fake.now
    yield fake
    app.dependency_overrides.pop(get_now, None)


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _patch_code(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(login_codes_module, "generate_elder_login_code", lambda: CODE)


def _set_cookie_lines(response: Any) -> dict[str, str]:
    lines: dict[str, str] = {}
    for line in response.headers.get_list("set-cookie"):
        name = line.split("=", 1)[0].strip()
        lines[name] = line
    return lines


def _cookie_value(response: Any, name: str) -> str:
    line = _set_cookie_lines(response)[name]
    return line.split(";", 1)[0].split("=", 1)[1]


def _session_cookies(response: Any) -> tuple[str, str]:
    return (
        _cookie_value(response, "dg_refresh"),
        _cookie_value(response, "dg_csrf"),
    )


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


def _register(
    client: TestClient, *, username: str = "sara", display_name: str = "سارا"
) -> tuple[str, dict[str, Any]]:
    response = register_companion(client, username=username, display_name=display_name)
    assert response.status_code == 201, response.text
    client.cookies.clear()
    body = response.json()
    return body["access_token"], body["user"]


def _create_draft(
    client: TestClient,
    token: str,
    elder_display_name: str = "مادر",
) -> dict[str, Any]:
    response = client.post(
        f"{API}/care-profiles",
        json={"elder_display_name": elder_display_name},
        headers=bearer(token),
    )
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
    *,
    code: str = CODE,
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


def _link_row(database_url: str, link_id: str) -> dict[str, Any]:
    rows = fetch_rows(
        database_url,
        "SELECT * FROM companion_links WHERE id = CAST(:id AS uuid)",
        id=link_id,
    )
    assert len(rows) == 1
    return rows[0]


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


def _audit_rows(
    database_url: str, action: str, profile_id: str | None = None
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM audit_logs WHERE action = :action"
    params: dict[str, Any] = {"action": action}
    if profile_id is not None:
        sql += " AND care_profile_id = CAST(:pid AS uuid)"
        params["pid"] = profile_id
    sql += " ORDER BY created_at, id"
    return fetch_rows(database_url, sql, **params)


def _active_profile(
    client: TestClient,
    database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    *,
    username: str = "sara",
    display_name: str = "سارا",
    elder_display_name: str = "مادر",
) -> dict[str, Any]:
    _patch_code(monkeypatch)
    companion_token, user = _register(
        client, username=username, display_name=display_name
    )
    draft = _create_draft(client, companion_token, elder_display_name)
    profile_id = draft["profile"]["id"]
    link_id = draft["access"]["link_id"]
    assert draft["profile"]["has_active_manager"] is False
    assert draft["profile"]["no_manager_warning"] is False

    code = _create_code(client, companion_token, profile_id).json()
    redeem = _redeem(client, code["challenge_id"])
    elder_token = redeem.json()["access_token"]
    refresh, csrf = _session_cookies(redeem)
    accept = client.post(
        f"{API}/elder/consent",
        json={"decision": "accept"},
        headers=bearer(elder_token),
    )
    assert accept.status_code == 200, accept.text
    sessions = _session_rows(database_url, profile_id)
    assert len(sessions) == 1
    return {
        "companion_token": companion_token,
        "companion_user": user,
        "profile_id": profile_id,
        "link_id": link_id,
        "elder_token": elder_token,
        "refresh": refresh,
        "csrf": csrf,
        "session_id": str(sessions[0]["id"]),
    }


def _link_path(profile_id: str, link_id: str, action: str) -> str:
    return f"{API}/care-profiles/{profile_id}/companions/{link_id}/{action}"


def test_list_companions_active_elder_response_pagination_and_access_errors(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = _active_profile(client, database_url, monkeypatch)
    profile_id = setup["profile_id"]
    link_id = setup["link_id"]
    user = setup["companion_user"]
    elder_token = setup["elder_token"]
    companion_token = setup["companion_token"]

    response = client.get(
        f"{API}/care-profiles/{profile_id}/companions", headers=bearer(elder_token)
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "items": [
            {
                "id": link_id,
                "care_profile_id": profile_id,
                "companion": {
                    "id": user["id"],
                    "username": "sara",
                    "display_name": "سارا",
                },
                "role": "manager",
                "status": "active",
                "is_creator": True,
                "consent_granted_at": _iso(FIXED_NOW),
                "consent_revoked_at": None,
                "created_at": _iso(FIXED_NOW),
            }
        ],
        "meta": {"limit": 20, "offset": 0, "total": 1},
    }

    second_page = client.get(
        f"{API}/care-profiles/{profile_id}/companions?limit=1&offset=1",
        headers=bearer(elder_token),
    )
    assert second_page.status_code == 200, second_page.text
    assert second_page.json() == {
        "items": [],
        "meta": {"limit": 1, "offset": 1, "total": 1},
    }

    invalid_limit = client.get(
        f"{API}/care-profiles/{profile_id}/companions?limit=0",
        headers=bearer(elder_token),
    )
    assert invalid_limit.status_code == 422
    assert invalid_limit.json()["error"]["code"] == "validation_error"

    companion_call = client.get(
        f"{API}/care-profiles/{profile_id}/companions", headers=bearer(companion_token)
    )
    assert companion_call.status_code == 403
    assert companion_call.json()["error"]["code"] == "forbidden"

    unauthenticated = client.get(f"{API}/care-profiles/{profile_id}/companions")
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["error"]["code"] == "unauthorized"

    second_draft = _create_draft(client, companion_token, "پدر")
    second_profile_id = second_draft["profile"]["id"]
    second_code = _create_code(client, companion_token, second_profile_id).json()
    pending_token = _redeem(client, second_code["challenge_id"]).json()["access_token"]

    pending_list = client.get(
        f"{API}/care-profiles/{second_profile_id}/companions",
        headers=bearer(pending_token),
    )
    assert pending_list.status_code == 409
    assert pending_list.json()["error"]["code"] == "profile_not_active"

    cross_profile = client.get(
        f"{API}/care-profiles/{profile_id}/companions", headers=bearer(pending_token)
    )
    assert cross_profile.status_code == 404
    assert cross_profile.json()["error"]["code"] == "not_found"

    active_to_pending = client.get(
        f"{API}/care-profiles/{second_profile_id}/companions",
        headers=bearer(elder_token),
    )
    assert active_to_pending.status_code == 404
    assert active_to_pending.json()["error"]["code"] == "not_found"

    missing = client.get(
        f"{API}/care-profiles/{uuid4()}/companions", headers=bearer(elder_token)
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"

    clock.advance(minutes=1)
    revoked = client.post(
        _link_path(profile_id, link_id, "revoke"), headers=bearer(elder_token)
    )
    assert revoked.status_code == 200, revoked.text
    after_revoke = client.get(
        f"{API}/care-profiles/{profile_id}/companions", headers=bearer(elder_token)
    )
    assert after_revoke.status_code == 200, after_revoke.text
    body = after_revoke.json()
    assert body["meta"] == {"limit": 20, "offset": 0, "total": 1}
    assert len(body["items"]) == 1
    assert body["items"][0]["status"] == "revoked"
    assert body["items"][0]["consent_revoked_at"] == _iso(clock.now)
    assert body["items"][0]["consent_granted_at"] == _iso(FIXED_NOW)


def test_list_companions_orders_by_created_at_then_id(
    client: TestClient,
    database_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = _active_profile(client, database_url, monkeypatch)
    profile_id = setup["profile_id"]
    creator_link_id = setup["link_id"]
    _, other_user = _register(client, username="ali", display_name="علی")
    earlier_link_id = uuid4()
    earlier_created = FIXED_NOW - timedelta(seconds=1)
    execute_write(
        database_url,
        "INSERT INTO companion_links (id, care_profile_id, user_id, role, "
        "status, is_creator, consent_granted_at, consent_revoked_at, created_at) "
        "VALUES (:id, CAST(:pid AS uuid), CAST(:uid AS uuid), 'manager', "
        "'revoked', false, :granted, :revoked, :created)",
        id=earlier_link_id,
        pid=profile_id,
        uid=other_user["id"],
        granted=FIXED_NOW - timedelta(minutes=10),
        revoked=FIXED_NOW - timedelta(minutes=5),
        created=earlier_created,
    )

    first = client.get(
        f"{API}/care-profiles/{profile_id}/companions?limit=1&offset=0",
        headers=bearer(setup["elder_token"]),
    )
    assert first.status_code == 200, first.text
    first_body = first.json()
    assert first_body["meta"] == {"limit": 1, "offset": 0, "total": 2}
    assert [item["id"] for item in first_body["items"]] == [str(earlier_link_id)]
    assert first_body["items"][0]["companion"] == {
        "id": other_user["id"],
        "username": "ali",
        "display_name": "علی",
    }
    assert first_body["items"][0]["status"] == "revoked"
    assert first_body["items"][0]["is_creator"] is False
    assert first_body["items"][0]["created_at"] == _iso(earlier_created)

    second = client.get(
        f"{API}/care-profiles/{profile_id}/companions?limit=1&offset=1",
        headers=bearer(setup["elder_token"]),
    )
    assert second.status_code == 200, second.text
    second_body = second.json()
    assert second_body["meta"] == {"limit": 1, "offset": 1, "total": 2}
    assert [item["id"] for item in second_body["items"]] == [creator_link_id]


def test_revoke_companion_blocks_access_invalidates_challenges_and_keeps_data(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = _active_profile(client, database_url, monkeypatch)
    profile_id = setup["profile_id"]
    link_id = setup["link_id"]
    user = setup["companion_user"]
    elder_token = setup["elder_token"]
    companion_token = setup["companion_token"]
    session_id = setup["session_id"]

    medication_id = insert_medication(database_url, profile_id, name="قرص فشار")
    pending_code = _create_code(client, companion_token, profile_id).json()
    assert (
        _challenge_row(database_url, pending_code["challenge_id"])["invalidated_at"]
        is None
    )

    clock.advance(minutes=1)
    revoke_time = clock.now
    revoked = client.post(
        _link_path(profile_id, link_id, "revoke"), headers=bearer(elder_token)
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json() == {
        "id": link_id,
        "care_profile_id": profile_id,
        "companion": {
            "id": user["id"],
            "username": "sara",
            "display_name": "سارا",
        },
        "role": "manager",
        "status": "revoked",
        "is_creator": True,
        "consent_granted_at": _iso(FIXED_NOW),
        "consent_revoked_at": _iso(revoke_time),
        "created_at": _iso(FIXED_NOW),
    }

    link_row = _link_row(database_url, link_id)
    assert link_row["status"] == "revoked"
    assert link_row["care_profile_id"] == UUID(profile_id)
    assert link_row["user_id"] == UUID(user["id"])
    assert link_row["role"] == "manager"
    assert link_row["is_creator"] is True
    assert link_row["consent_granted_at"] == FIXED_NOW
    assert link_row["consent_revoked_at"] == revoke_time
    assert _count(database_url, "companion_links") == 1
    assert _count(database_url, "care_profiles") == 1
    assert _count(database_url, "pill_boxes") == 1
    assert (
        _count(
            database_url,
            "medications",
            "id = CAST(:id AS uuid)",
            id=str(medication_id),
        )
        == 1
    )

    challenge = _challenge_row(database_url, pending_code["challenge_id"])
    assert challenge["invalidated_at"] == revoke_time
    assert challenge["consumed_at"] is None
    assert challenge["attempts"] == 0

    audits = _audit_rows(database_url, "consent.revoked", profile_id)
    assert len(audits) == 1
    audit = audits[0]
    assert audit["actor_type"] == "elder"
    assert str(audit["actor_id"]) == session_id
    assert str(audit["care_profile_id"]) == profile_id
    assert audit["target_type"] == "companion_link"
    assert audit["target_id"] == UUID(link_id)
    assert audit["meta"] == {}
    assert audit["created_at"] == revoke_time

    redeem = _redeem(client, pending_code["challenge_id"], expected=401)
    error = redeem.json()["error"]
    assert error["code"] == "invalid_or_expired_code"
    assert error["details"] is None

    me_companion = client.get(f"{API}/auth/me", headers=bearer(companion_token))
    assert me_companion.status_code == 200
    assert me_companion.json()["actor_type"] == "companion"

    listing = client.get(f"{API}/care-profiles", headers=bearer(companion_token))
    assert listing.status_code == 200
    assert listing.json() == {
        "items": [],
        "meta": {"limit": 20, "offset": 0, "total": 0},
    }

    profile = client.get(
        f"{API}/care-profiles/{profile_id}", headers=bearer(companion_token)
    )
    assert profile.status_code == 404
    assert profile.json()["error"]["code"] == "not_found"

    patch = client.patch(
        f"{API}/care-profiles/{profile_id}",
        json={"elder_display_name": "نام جدید"},
        headers=bearer(companion_token),
    )
    assert patch.status_code == 404
    assert patch.json()["error"]["code"] == "not_found"

    code_attempt = _create_code(client, companion_token, profile_id, expected=404)
    assert code_attempt.json()["error"]["code"] == "not_found"

    companion_list = client.get(
        f"{API}/care-profiles/{profile_id}/companions", headers=bearer(companion_token)
    )
    assert companion_list.status_code == 403
    assert companion_list.json()["error"]["code"] == "forbidden"

    companion_revoke = client.post(
        _link_path(profile_id, link_id, "revoke"), headers=bearer(companion_token)
    )
    assert companion_revoke.status_code == 403
    assert companion_revoke.json()["error"]["code"] == "forbidden"

    companion_grant = client.post(
        _link_path(profile_id, link_id, "grant"), headers=bearer(companion_token)
    )
    assert companion_grant.status_code == 403
    assert companion_grant.json()["error"]["code"] == "forbidden"

    elder_profile = client.get(
        f"{API}/care-profiles/{profile_id}", headers=bearer(elder_token)
    )
    assert elder_profile.status_code == 200, elder_profile.text
    elder_detail = elder_profile.json()
    assert elder_detail["profile"]["status"] == "active"
    assert elder_detail["profile"]["has_active_manager"] is False
    assert elder_detail["profile"]["no_manager_warning"] is True
    assert elder_detail["box"]["profile_id"] == profile_id
    assert elder_detail["box"]["size"] == 4
    assert elder_detail["access"] == {
        "actor_type": "elder",
        "role": None,
        "link_id": None,
        "link_status": None,
        "is_creator": False,
    }
    me_elder = client.get(f"{API}/auth/me", headers=bearer(elder_token))
    assert me_elder.status_code == 200
    assert me_elder.json()["session_stage"] == "full"

    clock.advance(minutes=1)
    again = client.post(
        _link_path(profile_id, link_id, "revoke"), headers=bearer(elder_token)
    )
    assert again.status_code == 200, again.text
    assert again.json() == revoked.json()
    assert _link_row(database_url, link_id)["consent_revoked_at"] == revoke_time
    assert len(_audit_rows(database_url, "consent.revoked", profile_id)) == 1
    challenge_after = _challenge_row(database_url, pending_code["challenge_id"])
    assert challenge_after["invalidated_at"] == revoke_time

    missing_link = client.post(
        _link_path(profile_id, str(uuid4()), "revoke"), headers=bearer(elder_token)
    )
    assert missing_link.status_code == 404
    assert missing_link.json()["error"]["code"] == "not_found"


def test_revoke_endpoint_drives_logout_guard_until_grant(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = _active_profile(client, database_url, monkeypatch)
    profile_id = setup["profile_id"]
    link_id = setup["link_id"]
    elder_token = setup["elder_token"]
    refresh = setup["refresh"]
    csrf = setup["csrf"]

    clock.advance(minutes=1)
    revoked = client.post(
        _link_path(profile_id, link_id, "revoke"), headers=bearer(elder_token)
    )
    assert revoked.status_code == 200, revoked.text

    detail = client.get(
        f"{API}/care-profiles/{profile_id}", headers=bearer(elder_token)
    )
    assert detail.status_code == 200
    assert detail.json()["profile"]["has_active_manager"] is False
    assert detail.json()["profile"]["no_manager_warning"] is True

    blocked = _post_with_cookies(
        client,
        f"{API}/auth/logout",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "logout_confirmation_required"
    assert _set_cookie_lines(blocked) == {}
    assert _session_rows(database_url, profile_id)[0]["revoked_at"] is None
    assert _audit_rows(database_url, "auth.logout", profile_id) == []

    still_valid = _post_with_cookies(
        client,
        f"{API}/auth/refresh",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert still_valid.status_code == 200, still_valid.text
    assert _cookie_value(still_valid, "dg_refresh") == refresh

    clock.advance(minutes=1)
    grant_time = clock.now
    granted = client.post(
        _link_path(profile_id, link_id, "grant"), headers=bearer(elder_token)
    )
    assert granted.status_code == 200, granted.text
    assert granted.json()["status"] == "active"
    assert granted.json()["consent_granted_at"] == _iso(grant_time)
    assert granted.json()["consent_revoked_at"] is None

    detail_after = client.get(
        f"{API}/care-profiles/{profile_id}", headers=bearer(elder_token)
    )
    assert detail_after.status_code == 200
    assert detail_after.json()["profile"]["has_active_manager"] is True
    assert detail_after.json()["profile"]["no_manager_warning"] is False

    logged_out = _post_with_cookies(
        client,
        f"{API}/auth/logout",
        {"dg_refresh": refresh, "dg_csrf": csrf},
        csrf=csrf,
    )
    assert logged_out.status_code == 204
    _assert_cleared_cookies(logged_out)
    session = _session_rows(database_url, profile_id)[0]
    assert session["revoked_at"] == clock.now
    assert session["revoked_reason"] == "logout"
    logout_audits = _audit_rows(database_url, "auth.logout", profile_id)
    assert len(logout_audits) == 1
    assert logout_audits[0]["actor_type"] == "elder"
    assert str(logout_audits[0]["actor_id"]) == setup["session_id"]


def test_grant_companion_restores_access_audits_and_is_idempotent(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = _active_profile(client, database_url, monkeypatch)
    profile_id = setup["profile_id"]
    link_id = setup["link_id"]
    user = setup["companion_user"]
    elder_token = setup["elder_token"]
    companion_token = setup["companion_token"]
    session_id = setup["session_id"]

    clock.advance(minutes=1)
    revoked = client.post(
        _link_path(profile_id, link_id, "revoke"), headers=bearer(elder_token)
    )
    assert revoked.status_code == 200, revoked.text
    blocked = client.get(
        f"{API}/care-profiles/{profile_id}", headers=bearer(companion_token)
    )
    assert blocked.status_code == 404

    clock.advance(minutes=1)
    grant_time = clock.now
    granted = client.post(
        _link_path(profile_id, link_id, "grant"), headers=bearer(elder_token)
    )
    assert granted.status_code == 200, granted.text
    assert granted.json() == {
        "id": link_id,
        "care_profile_id": profile_id,
        "companion": {
            "id": user["id"],
            "username": "sara",
            "display_name": "سارا",
        },
        "role": "manager",
        "status": "active",
        "is_creator": True,
        "consent_granted_at": _iso(grant_time),
        "consent_revoked_at": None,
        "created_at": _iso(FIXED_NOW),
    }

    link_row = _link_row(database_url, link_id)
    assert link_row["status"] == "active"
    assert link_row["role"] == "manager"
    assert link_row["is_creator"] is True
    assert link_row["consent_granted_at"] == grant_time
    assert link_row["consent_revoked_at"] is None
    assert _count(database_url, "companion_links") == 1
    assert _count(database_url, "care_profiles") == 1

    grant_audits = _audit_rows(database_url, "consent.granted", profile_id)
    assert len(grant_audits) == 2
    assert grant_audits[0]["created_at"] == FIXED_NOW
    audit = grant_audits[1]
    assert audit["actor_type"] == "elder"
    assert str(audit["actor_id"]) == session_id
    assert str(audit["care_profile_id"]) == profile_id
    assert audit["target_type"] == "companion_link"
    assert audit["target_id"] == UUID(link_id)
    assert audit["meta"] == {}
    assert audit["created_at"] == grant_time

    profile = client.get(
        f"{API}/care-profiles/{profile_id}", headers=bearer(companion_token)
    )
    assert profile.status_code == 200, profile.text
    detail = profile.json()
    assert detail["profile"]["has_active_manager"] is True
    assert detail["profile"]["no_manager_warning"] is False
    assert detail["access"]["actor_type"] == "companion"
    assert detail["access"]["role"] == "manager"
    assert detail["access"]["link_status"] == "active"
    listing = client.get(f"{API}/care-profiles", headers=bearer(companion_token))
    assert listing.status_code == 200
    assert listing.json()["meta"]["total"] == 1
    assert listing.json()["items"][0]["id"] == profile_id

    clock.advance(minutes=1)
    repeat = client.post(
        _link_path(profile_id, link_id, "grant"), headers=bearer(elder_token)
    )
    assert repeat.status_code == 200, repeat.text
    assert repeat.json() == granted.json()
    assert _link_row(database_url, link_id)["consent_granted_at"] == grant_time
    assert len(_audit_rows(database_url, "consent.granted", profile_id)) == 2

    companion_grant = client.post(
        _link_path(profile_id, link_id, "grant"), headers=bearer(companion_token)
    )
    assert companion_grant.status_code == 403
    assert companion_grant.json()["error"]["code"] == "forbidden"
    missing = client.post(
        _link_path(profile_id, str(uuid4()), "grant"), headers=bearer(elder_token)
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"
    assert len(_audit_rows(database_url, "consent.granted", profile_id)) == 2

    code = _create_code(client, companion_token, profile_id).json()
    redeemed = _redeem(client, code["challenge_id"])
    assert redeemed.json()["session_stage"] == "full"
    assert redeemed.json()["profile"]["status"] == "active"
    old_elder = client.get(f"{API}/auth/me", headers=bearer(elder_token))
    assert old_elder.status_code == 401
    assert old_elder.json()["error"]["code"] == "unauthorized"


def test_grant_rejects_non_revoked_link_and_pending_session_scope(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = _active_profile(client, database_url, monkeypatch)
    profile_id = setup["profile_id"]
    link_id = setup["link_id"]
    elder_token = setup["elder_token"]
    companion_token = setup["companion_token"]

    already_active = client.post(
        _link_path(profile_id, link_id, "grant"), headers=bearer(elder_token)
    )
    assert already_active.status_code == 200, already_active.text
    assert already_active.json()["status"] == "active"
    assert already_active.json()["consent_granted_at"] == _iso(FIXED_NOW)
    assert already_active.json()["consent_revoked_at"] is None
    assert len(_audit_rows(database_url, "consent.granted", profile_id)) == 1

    execute_write(
        database_url,
        "UPDATE companion_links SET status = 'setup', consent_revoked_at = NULL "
        "WHERE id = CAST(:id AS uuid)",
        id=link_id,
    )
    not_revoked = client.post(
        _link_path(profile_id, link_id, "grant"), headers=bearer(elder_token)
    )
    assert not_revoked.status_code == 409
    error = not_revoked.json()["error"]
    assert error["code"] == "link_not_revoked"
    assert error["details"] is None
    assert _link_row(database_url, link_id)["status"] == "setup"
    assert len(_audit_rows(database_url, "consent.granted", profile_id)) == 1

    pending_draft = _create_draft(client, companion_token, "پدر")
    pending_profile_id = pending_draft["profile"]["id"]
    pending_link_id = pending_draft["access"]["link_id"]
    pending_code = _create_code(client, companion_token, pending_profile_id).json()
    pending_token = _redeem(client, pending_code["challenge_id"]).json()["access_token"]

    companion_list = client.get(
        f"{API}/care-profiles/{pending_profile_id}/companions",
        headers=bearer(companion_token),
    )
    assert companion_list.status_code == 403
    assert companion_list.json()["error"]["code"] == "forbidden"

    for method, path in (
        ("get", f"{API}/care-profiles/{pending_profile_id}/companions"),
        ("post", _link_path(pending_profile_id, pending_link_id, "revoke")),
        ("post", _link_path(pending_profile_id, pending_link_id, "grant")),
    ):
        response = getattr(client, method)(path, headers=bearer(pending_token))
        assert response.status_code == 409, response.text
        assert response.json()["error"]["code"] == "profile_not_active"

    clock.advance(minutes=1)
    cross_profile = client.post(
        _link_path(pending_profile_id, pending_link_id, "revoke"),
        headers=bearer(elder_token),
    )
    assert cross_profile.status_code == 404
    assert cross_profile.json()["error"]["code"] == "not_found"


def test_openapi_lists_companion_consent_endpoints(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "get" in paths["/api/v1/care-profiles/{profile_id}/companions"]
    assert (
        "post"
        in paths["/api/v1/care-profiles/{profile_id}/companions/{link_id}/revoke"]
    )
    assert (
        "post" in paths["/api/v1/care-profiles/{profile_id}/companions/{link_id}/grant"]
    )
    assert set(paths["/api/v1/care-profiles/{profile_id}/companions"]) == {"get"}
