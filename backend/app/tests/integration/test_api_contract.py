from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.api.v1.deps import get_now
from app.cli import main as cli_main
from app.db.session import get_engine
from app.main import app
from app.tests.integration.care_profile_test_utils import (
    FakeClock,
    activate_profile,
    bearer,
    insert_medication,
    insert_schedule,
    register_companion,
)

API = "/api/v1"
PROFILE_ID = "00000000-0000-4000-8000-000000000001"
MEDICATION_ID = "00000000-0000-4000-8000-000000000002"
SCHEDULE_ID = "00000000-0000-4000-8000-000000000003"
APPOINTMENT_ID = "00000000-0000-4000-8000-000000000004"
LINK_ID = "00000000-0000-4000-8000-000000000005"
DOSE_ID = "00000000-0000-4000-8000-000000000006"


@pytest.fixture()
def clock() -> Iterator[FakeClock]:
    fake = FakeClock()
    app.dependency_overrides[get_now] = lambda: fake.now
    yield fake
    app.dependency_overrides.pop(get_now, None)


def test_openapi_documents_error_envelopes_fields_and_phase_one_surface(
    client: TestClient,
) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    spec = response.json()
    paths = spec["paths"]

    api_operations = [
        (path, method, operation)
        for path, methods in paths.items()
        if path.startswith(f"{API}/")
        for method, operation in methods.items()
        if method in {"get", "post", "patch", "put", "delete"}
    ]
    assert len(api_operations) == 38
    for path, method, operation in api_operations:
        errors = {
            status: definition
            for status, definition in operation["responses"].items()
            if int(status) >= 400
        }
        assert errors, f"Missing documented errors for {method.upper()} {path}"
        for status, definition in errors.items():
            schema = definition["content"]["application/json"]["schema"]
            assert schema == {"$ref": "#/components/schemas/ErrorEnvelope"}, (
                f"Wrong error schema for {method.upper()} {path} ({status})"
            )

    error_code_schema = spec["components"]["schemas"]["ErrorDetail"]["properties"][
        "code"
    ]
    assert {
        "duplicate_schedule",
        "duplicate_today_warning",
        "logout_confirmation_required",
        "dose_not_due",
    }.issubset(error_code_schema["examples"])
    assert (
        "confirmed_times_today"
        in spec["components"]["schemas"]["DoseResponse"]["properties"]
    )
    assert (
        "next_appointment"
        in spec["components"]["schemas"]["ElderTodayResponse"]["properties"]
    )
    assert "409" in paths[f"{API}/auth/logout"]["post"]["responses"]
    assert "400" in paths[f"{API}/care-profiles"]["post"]["responses"]
    assert (
        "400"
        in paths[
            f"{API}/care-profiles/{{profile_id}}/medications/{{medication_id}}/schedules"
        ]["post"]["responses"]
    )
    assert (
        "409"
        in paths[
            f"{API}/care-profiles/{{profile_id}}/medications/{{medication_id}}/schedules"
        ]["post"]["responses"]
    )

    list_paths = (
        f"{API}/care-profiles",
        f"{API}/care-profiles/{{profile_id}}/companions",
        f"{API}/care-profiles/{{profile_id}}/medications",
        f"{API}/care-profiles/{{profile_id}}/schedules",
        f"{API}/care-profiles/{{profile_id}}/appointments",
    )
    for path in list_paths:
        parameters = paths[path]["get"]["parameters"]
        assert {"limit", "offset"}.issubset(
            {parameter["name"] for parameter in parameters}
        )

    assert not any("audit" in path or "export" in path for path in paths)
    assert "delete" not in paths[f"{API}/care-profiles/{{profile_id}}"]


def test_guest_gets_unified_401_on_every_protected_api_operation(
    client: TestClient,
) -> None:
    calls = [
        ("GET", f"{API}/auth/me", None),
        ("GET", f"{API}/care-profiles", None),
        ("POST", f"{API}/care-profiles", {"elder_display_name": "مادر"}),
        ("GET", f"{API}/care-profiles/{PROFILE_ID}", None),
        ("PATCH", f"{API}/care-profiles/{PROFILE_ID}", {"dose_window_minutes": 90}),
        ("POST", f"{API}/care-profiles/{PROFILE_ID}/elder-login-codes", None),
        ("GET", f"{API}/care-profiles/{PROFILE_ID}/companions", None),
        (
            "POST",
            f"{API}/care-profiles/{PROFILE_ID}/companions/{LINK_ID}/revoke",
            None,
        ),
        (
            "POST",
            f"{API}/care-profiles/{PROFILE_ID}/companions/{LINK_ID}/grant",
            None,
        ),
        ("GET", f"{API}/elder/consent", None),
        ("POST", f"{API}/elder/consent", {"decision": "accept"}),
        ("GET", f"{API}/care-profiles/{PROFILE_ID}/medications", None),
        (
            "POST",
            f"{API}/care-profiles/{PROFILE_ID}/medications",
            {"name": "دارو"},
        ),
        (
            "GET",
            f"{API}/care-profiles/{PROFILE_ID}/medications/{MEDICATION_ID}",
            None,
        ),
        (
            "PATCH",
            f"{API}/care-profiles/{PROFILE_ID}/medications/{MEDICATION_ID}",
            {"name": "داروی تازه"},
        ),
        (
            "DELETE",
            f"{API}/care-profiles/{PROFILE_ID}/medications/{MEDICATION_ID}",
            None,
        ),
        (
            "GET",
            f"{API}/care-profiles/{PROFILE_ID}/schedules",
            None,
        ),
        (
            "POST",
            f"{API}/care-profiles/{PROFILE_ID}/medications/{MEDICATION_ID}/schedules",
            {
                "dose_amount": "یک قرص",
                "times": ["10:00"],
                "weekdays": [1],
                "start_date": "2026-12-28",
            },
        ),
        (
            "PATCH",
            f"{API}/care-profiles/{PROFILE_ID}/schedules/{SCHEDULE_ID}",
            {"times": ["11:00"]},
        ),
        (
            "DELETE",
            f"{API}/care-profiles/{PROFILE_ID}/schedules/{SCHEDULE_ID}",
            None,
        ),
        ("GET", f"{API}/care-profiles/{PROFILE_ID}/pill-box", None),
        (
            "PATCH",
            f"{API}/care-profiles/{PROFILE_ID}/pill-box",
            {"size": 4},
        ),
        (
            "PUT",
            f"{API}/care-profiles/{PROFILE_ID}/pill-box/layout",
            {"assignments": []},
        ),
        (
            "POST",
            f"{API}/care-profiles/{PROFILE_ID}/pill-box/acknowledge-layout",
            None,
        ),
        ("GET", f"{API}/care-profiles/{PROFILE_ID}/appointments", None),
        (
            "POST",
            f"{API}/care-profiles/{PROFILE_ID}/appointments",
            {"doctor_name": "پزشک", "starts_at": "2026-12-30T12:00:00Z"},
        ),
        (
            "PATCH",
            f"{API}/care-profiles/{PROFILE_ID}/appointments/{APPOINTMENT_ID}",
            {"doctor_name": "پزشک تازه"},
        ),
        (
            "DELETE",
            f"{API}/care-profiles/{PROFILE_ID}/appointments/{APPOINTMENT_ID}",
            None,
        ),
        ("GET", f"{API}/elder/today", None),
        ("POST", f"{API}/elder/doses/{DOSE_ID}/present", None),
        ("POST", f"{API}/elder/doses/{DOSE_ID}/snooze", None),
        ("POST", f"{API}/elder/doses/{DOSE_ID}/confirm", None),
        ("POST", f"{API}/elder/doses/{DOSE_ID}/undo-confirm", None),
    ]

    for method, path, payload in calls:
        response = client.request(
            method,
            path,
            **({"json": payload} if payload is not None else {}),
        )
        assert response.status_code == 401, f"{method} {path}: {response.text}"
        assert response.json()["error"]["code"] == "unauthorized"

    refresh = client.post(f"{API}/auth/refresh")
    assert refresh.status_code == 401
    assert refresh.json()["error"]["code"] == "unauthorized"
    assert client.post(f"{API}/auth/logout").status_code == 204


def test_cli_does_not_offer_profile_export_or_deletion(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        cli_main(["--help"])

    assert exit_info.value.code == 0
    help_text = capsys.readouterr().out
    assert "reset-companion-password" in help_text
    assert "delete-profile" not in help_text
    assert "export-profile" not in help_text


def test_care_profile_list_statement_count_does_not_grow_with_active_profiles(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    companion = register_companion(client)
    client.cookies.clear()
    token = companion.json()["access_token"]
    headers = bearer(token)

    def create_active_profile(name: str) -> str:
        response = client.post(
            f"{API}/care-profiles",
            json={"elder_display_name": name},
            headers=headers,
        )
        assert response.status_code == 201, response.text
        profile_id = response.json()["profile"]["id"]
        medication_id = insert_medication(database_url, profile_id)
        insert_schedule(database_url, medication_id, times=["15:00"])
        activate_profile(database_url, profile_id, activated_at=clock.now)
        return profile_id

    create_active_profile("مادر")

    def list_profiles_and_count_statements() -> tuple[int, int]:
        statements: list[str] = []

        def capture_selects(
            connection: object,
            cursor: object,
            statement: str,
            parameters: object,
            context: object,
            executemany: bool,
        ) -> None:
            statements.append(statement)

        engine = get_engine().sync_engine
        event.listen(engine, "before_cursor_execute", capture_selects)
        try:
            response = client.get(f"{API}/care-profiles", headers=headers)
        finally:
            event.remove(engine, "before_cursor_execute", capture_selects)
        assert response.status_code == 200, response.text
        return response.json()["meta"]["total"], len(statements)

    one_profile_total, one_profile_statements = list_profiles_and_count_statements()
    assert one_profile_total == 1
    create_active_profile("پدر")
    create_active_profile("همراه")
    three_profile_total, three_profile_statements = list_profiles_and_count_statements()

    assert three_profile_total == 3
    assert three_profile_statements == one_profile_statements
