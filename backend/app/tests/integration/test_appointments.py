from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.api.v1.deps import get_now
from app.main import app
from app.tests.integration.care_profile_test_utils import (
    FakeClock,
    activate_profile,
    bearer,
    execute_write,
    fetch_rows,
    insert_elder_session,
    register_companion,
)

API = "/api/v1"


@pytest.fixture()
def clock() -> Iterator[FakeClock]:
    fake = FakeClock()
    app.dependency_overrides[get_now] = lambda: fake.now
    yield fake
    app.dependency_overrides.pop(get_now, None)


def _register(
    client: TestClient, *, username: str = "sara", display_name: str = "سارا"
) -> str:
    response = register_companion(client, username=username, display_name=display_name)
    assert response.status_code == 201, response.text
    client.cookies.clear()
    return response.json()["access_token"]


def _create_profile(client: TestClient, token: str) -> str:
    response = client.post(
        f"{API}/care-profiles",
        json={"elder_display_name": "مادر"},
        headers=bearer(token),
    )
    assert response.status_code == 201, response.text
    return response.json()["profile"]["id"]


def _appointment(
    starts_at: str = "2026-12-30T07:00:00Z",
    **overrides: Any,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "doctor_name": "  دکتر رضایی  ",
        "specialty": "قلب",
        "location": "کلینیک مهر",
        "starts_at": starts_at,
        "notes": "کارت بیمه همراه باشد",
    }
    payload.update(overrides)
    return payload


def _count(database_url: str, action: str) -> int:
    return int(
        fetch_rows(
            database_url,
            "SELECT count(*) AS total FROM audit_logs WHERE action = :action",
            action=action,
        )[0]["total"]
    )


def test_appointment_create_update_delete_and_audit(
    client: TestClient, database_url: str
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    headers = bearer(token)

    created = client.post(
        f"{API}/care-profiles/{profile_id}/appointments",
        json=_appointment("2026-12-30T10:30:00+03:30"),
        headers=headers,
    )
    assert created.status_code == 201, created.text
    appointment = created.json()
    appointment_id = appointment["id"]
    assert appointment["doctor_name"] == "دکتر رضایی"
    assert appointment["starts_at"] == "2026-12-30T07:00:00Z"
    assert appointment["care_profile_id"] == profile_id
    assert _count(database_url, "appointment.created") == 1

    updated = client.patch(
        f"{API}/care-profiles/{profile_id}/appointments/{appointment_id}",
        json={
            "location": None,
            "starts_at": "2026-12-31T12:00:00+03:00",
        },
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["location"] is None
    assert updated.json()["starts_at"] == "2026-12-31T09:00:00Z"
    assert _count(database_url, "appointment.updated") == 1

    deleted = client.delete(
        f"{API}/care-profiles/{profile_id}/appointments/{appointment_id}",
        headers=headers,
    )
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert _count(database_url, "appointment.deleted") == 1
    assert (
        fetch_rows(
            database_url,
            "SELECT count(*) AS total FROM appointments WHERE id = CAST(:id AS uuid)",
            id=appointment_id,
        )[0]["total"]
        == 0
    )
    assert (
        fetch_rows(
            database_url,
            "SELECT count(*) AS total FROM dose_events "
            "WHERE care_profile_id = CAST(:profile_id AS uuid)",
            profile_id=profile_id,
        )[0]["total"]
        == 0
    )
    assert _count(database_url, "dose.state_resolved") == 0


def test_appointment_list_filters_inclusively_sorts_and_paginates(
    client: TestClient,
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    headers = bearer(token)
    starts = [
        "2026-12-30T07:00:00Z",
        "2026-12-30T11:30:00+03:30",
        "2026-12-31T11:30:00+03:00",
    ]
    for index, starts_at in enumerate(starts):
        created = client.post(
            f"{API}/care-profiles/{profile_id}/appointments",
            json=_appointment(starts_at, doctor_name=f"پزشک {index}"),
            headers=headers,
        )
        assert created.status_code == 201, created.text

    filtered = client.get(
        f"{API}/care-profiles/{profile_id}/appointments",
        params={
            "from": "2026-12-30T07:00:00Z",
            "to": "2026-12-30T08:00:00Z",
            "limit": 1,
            "offset": 1,
        },
        headers=headers,
    )
    assert filtered.status_code == 200, filtered.text
    assert filtered.json()["meta"] == {"limit": 1, "offset": 1, "total": 2}
    assert filtered.json()["items"][0]["doctor_name"] == "پزشک 1"
    assert filtered.json()["items"][0]["starts_at"] == "2026-12-30T08:00:00Z"

    at_boundary = client.get(
        f"{API}/care-profiles/{profile_id}/appointments",
        params={
            "from": "2026-12-30T07:00:00Z",
            "to": "2026-12-30T07:00:00Z",
        },
        headers=headers,
    )
    assert at_boundary.status_code == 200
    assert at_boundary.json()["meta"]["total"] == 1
    assert len(at_boundary.json()["items"]) == 1


def test_appointment_validation_rejects_naive_dates_and_out_of_range_fields(
    client: TestClient,
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    headers = bearer(token)
    path = f"{API}/care-profiles/{profile_id}/appointments"

    invalid_payloads = (
        _appointment(starts_at="2026-12-30T07:00:00"),
        _appointment(doctor_name="   "),
        _appointment(doctor_name="د" * 121),
        _appointment(specialty="س" * 121),
        _appointment(location="م" * 201),
        _appointment(notes="ن" * 1001),
    )
    for payload in invalid_payloads:
        response = client.post(path, json=payload, headers=headers)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"

    null_name = client.patch(
        f"{path}/00000000-0000-4000-8000-000000000001",
        json={"doctor_name": None},
        headers=headers,
    )
    assert null_name.status_code == 422

    invalid_filter = client.get(
        path,
        params={"from": "2026-12-30T07:00:00"},
        headers=headers,
    )
    assert invalid_filter.status_code == 422
    assert invalid_filter.json()["error"]["details"][0]["field"] == "from"


def test_appointment_permissions_for_setup_manager_viewer_and_elder(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    path = f"{API}/care-profiles/{profile_id}/appointments"
    setup_create = client.post(path, json=_appointment(), headers=bearer(token))
    assert setup_create.status_code == 201, setup_create.text
    appointment_id = setup_create.json()["id"]

    activate_profile(database_url, profile_id, activated_at=clock.now)
    manager_create = client.post(path, json=_appointment(), headers=bearer(token))
    assert manager_create.status_code == 201, manager_create.text
    manager_appointment_id = manager_create.json()["id"]
    manager_update = client.patch(
        f"{path}/{manager_appointment_id}",
        json={"doctor_name": "پزشک مدیر"},
        headers=bearer(token),
    )
    assert manager_update.status_code == 200
    manager_delete = client.delete(
        f"{path}/{manager_appointment_id}",
        headers=bearer(token),
    )
    assert manager_delete.status_code == 204
    _session_id, elder_token = insert_elder_session(
        database_url, profile_id, now=clock.now
    )
    elder_headers = bearer(elder_token)
    assert client.get(path, headers=elder_headers).status_code == 200

    writes = (
        client.post(path, json=_appointment(), headers=elder_headers),
        client.patch(
            f"{path}/{appointment_id}",
            json={"doctor_name": "پزشک تازه"},
            headers=elder_headers,
        ),
        client.delete(f"{path}/{appointment_id}", headers=elder_headers),
    )
    assert [response.status_code for response in writes] == [403, 403, 403]

    execute_write(
        database_url,
        "UPDATE companion_links SET role = 'viewer' "
        "WHERE care_profile_id = CAST(:profile_id AS uuid)",
        profile_id=profile_id,
    )
    assert client.get(path, headers=bearer(token)).status_code == 200
    viewer_writes = (
        client.post(path, json=_appointment(), headers=bearer(token)),
        client.patch(
            f"{path}/{appointment_id}",
            json={"doctor_name": "پزشک تازه"},
            headers=bearer(token),
        ),
        client.delete(f"{path}/{appointment_id}", headers=bearer(token)),
    )
    assert [response.status_code for response in viewer_writes] == [403, 403, 403]

    other_token = _register(client, username="nima", display_name="نیما")
    hidden = client.get(path, headers=bearer(other_token))
    assert hidden.status_code == 404


def test_appointment_list_requires_offset_aware_filters_and_unknown_ids_are_404(
    client: TestClient,
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    headers = bearer(token)
    unknown = UUID("00000000-0000-4000-8000-000000000002")

    read_unknown = client.patch(
        f"{API}/care-profiles/{profile_id}/appointments/{unknown}",
        json={"doctor_name": "پزشک"},
        headers=headers,
    )
    delete_unknown = client.delete(
        f"{API}/care-profiles/{profile_id}/appointments/{unknown}",
        headers=headers,
    )
    assert read_unknown.status_code == 404
    assert delete_unknown.status_code == 404

    invalid_limit = client.get(
        f"{API}/care-profiles/{profile_id}/appointments?limit=0",
        headers=headers,
    )
    assert invalid_limit.status_code == 422
