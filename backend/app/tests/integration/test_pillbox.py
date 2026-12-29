from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.v1.deps import get_now
from app.main import app
from app.tests.integration.care_profile_test_utils import (
    FIXED_NOW,
    FakeClock,
    activate_profile,
    bearer,
    execute_write,
    fetch_rows,
    insert_elder_session,
    insert_medication,
    register_companion,
)

API = "/api/v1"


@pytest.fixture()
def clock() -> Iterator[FakeClock]:
    fake = FakeClock()
    app.dependency_overrides[get_now] = lambda: fake.now
    yield fake
    app.dependency_overrides.pop(get_now, None)


def _register(client: TestClient) -> str:
    response = register_companion(client)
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


def _box(client: TestClient, profile_id: str, token: str) -> dict[str, Any]:
    response = client.get(
        f"{API}/care-profiles/{profile_id}/pill-box",
        headers=bearer(token),
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_pill_box_view_lists_all_compartments_and_unlimited_outside_medicines(
    client: TestClient, database_url: str
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    medication_ids = [
        insert_medication(
            database_url,
            profile_id,
            name=f"داروی {index}",
        )
        for index in range(8)
    ]
    resize = client.patch(
        f"{API}/care-profiles/{profile_id}/pill-box",
        json={"size": 6},
        headers=bearer(token),
    )
    assert resize.status_code == 200, resize.text

    updated = client.put(
        f"{API}/care-profiles/{profile_id}/pill-box/layout",
        json={
            "assignments": [
                {"compartment_number": index + 1, "medication_id": str(medication_id)}
                for index, medication_id in enumerate(medication_ids[:6])
            ]
        },
        headers=bearer(token),
    )
    assert updated.status_code == 200, updated.text
    box = updated.json()
    assert box["size"] == 6
    assert [item["number"] for item in box["compartments"]] == [1, 2, 3, 4, 5, 6]
    assert [item["number"] for item in box["compartments"] if item["medication"]] == [
        1,
        2,
        3,
        4,
        5,
        6,
    ]
    assert [item["name"] for item in box["outside_box"]] == [
        "داروی 6",
        "داروی 7",
    ]


def test_shrink_conflict_returns_ids_without_partial_changes(
    client: TestClient, database_url: str
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    resized = client.patch(
        f"{API}/care-profiles/{profile_id}/pill-box",
        json={"size": 6},
        headers=bearer(token),
    )
    assert resized.status_code == 200
    medication_id = insert_medication(database_url, profile_id, compartment_number=6)
    activate_profile(database_url, profile_id)
    before_audits = fetch_rows(
        database_url,
        "SELECT count(*) AS total FROM audit_logs "
        "WHERE action = 'pill_box.size_changed'",
    )[0]["total"]

    response = client.patch(
        f"{API}/care-profiles/{profile_id}/pill-box",
        json={"size": 2},
        headers=bearer(token),
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "box_shrink_conflict"
    assert response.json()["error"]["details"]["medication_ids"] == [str(medication_id)]
    assert _box(client, profile_id, token)["size"] == 6
    after_audits = fetch_rows(
        database_url,
        "SELECT count(*) AS total FROM audit_logs "
        "WHERE action = 'pill_box.size_changed'",
    )[0]["total"]
    assert after_audits == before_audits


def test_active_layout_change_warns_and_elder_acknowledges_idempotently(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    medication_id = insert_medication(database_url, profile_id)
    activate_profile(database_url, profile_id)
    _, elder_token = insert_elder_session(database_url, profile_id, now=clock.now)
    headers = bearer(token)

    execute_write(
        database_url,
        "UPDATE companion_links SET role = 'viewer' "
        "WHERE care_profile_id = CAST(:profile_id AS uuid)",
        profile_id=profile_id,
    )
    viewer_size = client.patch(
        f"{API}/care-profiles/{profile_id}/pill-box",
        json={"size": 6},
        headers=headers,
    )
    viewer_layout = client.put(
        f"{API}/care-profiles/{profile_id}/pill-box/layout",
        json={"assignments": []},
        headers=headers,
    )
    assert viewer_size.status_code == 403
    assert viewer_layout.status_code == 403
    execute_write(
        database_url,
        "UPDATE companion_links SET role = 'manager' "
        "WHERE care_profile_id = CAST(:profile_id AS uuid)",
        profile_id=profile_id,
    )

    changed = client.put(
        f"{API}/care-profiles/{profile_id}/pill-box/layout",
        json={
            "assignments": [
                {"compartment_number": 2, "medication_id": str(medication_id)}
            ]
        },
        headers=headers,
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["layout_ack_required"] is True
    assert changed.json()["layout_acknowledged_at"] is None

    elder_headers = bearer(elder_token)
    first_acknowledgment = client.post(
        f"{API}/care-profiles/{profile_id}/pill-box/acknowledge-layout",
        headers=elder_headers,
    )
    assert first_acknowledgment.status_code == 200
    assert first_acknowledgment.json()["layout_ack_required"] is False

    repeated = client.post(
        f"{API}/care-profiles/{profile_id}/pill-box/acknowledge-layout",
        headers=elder_headers,
    )
    assert repeated.status_code == 200
    assert (
        repeated.json()["layout_acknowledged_at"]
        == first_acknowledgment.json()["layout_acknowledged_at"]
    )
    assert (
        fetch_rows(
            database_url,
            "SELECT count(*) AS total FROM audit_logs "
            "WHERE action = 'pill_box.layout_acknowledged'",
        )[0]["total"]
        == 1
    )

    changed_again = client.put(
        f"{API}/care-profiles/{profile_id}/pill-box/layout",
        json={
            "assignments": [
                {"compartment_number": 3, "medication_id": str(medication_id)}
            ]
        },
        headers=headers,
    )
    assert changed_again.status_code == 200
    assert changed_again.json()["layout_ack_required"] is True
    assert changed_again.json()["layout_acknowledged_at"] is None

    size_change = client.patch(
        f"{API}/care-profiles/{profile_id}/pill-box",
        json={"size": 6},
        headers=headers,
    )
    assert size_change.status_code == 200
    assert size_change.json()["layout_ack_required"] is True
    assert size_change.json()["layout_acknowledged_at"] is None

    denied_size = client.patch(
        f"{API}/care-profiles/{profile_id}/pill-box",
        json={"size": 2},
        headers=elder_headers,
    )
    denied_layout = client.put(
        f"{API}/care-profiles/{profile_id}/pill-box/layout",
        json={"assignments": []},
        headers=elder_headers,
    )
    assert denied_size.status_code == 403
    assert denied_layout.status_code == 403

    acknowledged = client.post(
        f"{API}/care-profiles/{profile_id}/pill-box/acknowledge-layout",
        headers=elder_headers,
    )
    assert acknowledged.status_code == 200, acknowledged.text
    assert acknowledged.json()["layout_ack_required"] is False
    assert acknowledged.json()["layout_acknowledged_by"] == {
        "actor_type": "elder",
        "id": str(_elder_session_id(database_url, profile_id)),
    }

    acknowledged_at = acknowledged.json()["layout_acknowledged_at"]
    repeated = client.post(
        f"{API}/care-profiles/{profile_id}/pill-box/acknowledge-layout",
        headers=elder_headers,
    )
    assert repeated.status_code == 200
    assert repeated.json()["layout_acknowledged_at"] == acknowledged_at
    assert (
        fetch_rows(
            database_url,
            "SELECT count(*) AS total FROM audit_logs "
            "WHERE action = 'pill_box.layout_acknowledged'",
        )[0]["total"]
        == 2
    )


def _elder_session_id(database_url: str, profile_id: str) -> str:
    row = fetch_rows(
        database_url,
        "SELECT id FROM auth_sessions WHERE care_profile_id = "
        "CAST(:profile_id AS uuid) "
        "AND actor_type = 'elder'",
        profile_id=profile_id,
    )[0]
    return str(row["id"])


def test_draft_layout_does_not_set_warning_and_layout_replacement_is_atomic(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    first = insert_medication(database_url, profile_id, compartment_number=1)
    second = insert_medication(database_url, profile_id, compartment_number=2)

    swapped = client.put(
        f"{API}/care-profiles/{profile_id}/pill-box/layout",
        json={
            "assignments": [
                {"compartment_number": 1, "medication_id": str(second)},
                {"compartment_number": 2, "medication_id": str(first)},
            ]
        },
        headers=bearer(token),
    )
    assert swapped.status_code == 200, swapped.text
    assert swapped.json()["layout_ack_required"] is False
    assert {
        item["number"]: item["medication"]["id"]
        for item in swapped.json()["compartments"]
        if item["medication"]
    } == {1: str(second), 2: str(first)}

    resized = client.patch(
        f"{API}/care-profiles/{profile_id}/pill-box",
        json={"size": 6},
        headers=bearer(token),
    )
    assert resized.status_code == 200
    assert resized.json()["layout_ack_required"] is False
    activate_profile(database_url, profile_id)
    assert _box(client, profile_id, token)["layout_ack_required"] is False
    assert (
        fetch_rows(
            database_url,
            "SELECT count(*) AS total FROM audit_logs "
            "WHERE action = 'pill_box.layout_changed' OR "
            "action = 'pill_box.size_changed'",
        )[0]["total"]
        == 2
    )
    assert clock.now == FIXED_NOW


def test_layout_rejects_duplicates_out_of_range_and_archived_medicines(
    client: TestClient, database_url: str
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    first = insert_medication(database_url, profile_id)
    second = insert_medication(database_url, profile_id, name="داروی دیگر")
    archived = insert_medication(
        database_url, profile_id, name="داروی بایگانی", status="archived"
    )
    headers = bearer(token)

    invalid_size = client.patch(
        f"{API}/care-profiles/{profile_id}/pill-box",
        json={"size": 3},
        headers=headers,
    )
    assert invalid_size.status_code == 422
    assert invalid_size.json()["error"]["details"][0]["code"] == (
        "invalid_pill_box_size"
    )

    for assignments in (
        [
            {"compartment_number": 1, "medication_id": str(first)},
            {"compartment_number": 1, "medication_id": str(second)},
        ],
        [
            {"compartment_number": 1, "medication_id": str(first)},
            {"compartment_number": 2, "medication_id": str(first)},
        ],
        [{"compartment_number": 5, "medication_id": str(first)}],
    ):
        response = client.put(
            f"{API}/care-profiles/{profile_id}/pill-box/layout",
            json={"assignments": assignments},
            headers=headers,
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "layout_invalid"

    archived_response = client.put(
        f"{API}/care-profiles/{profile_id}/pill-box/layout",
        json={
            "assignments": [{"compartment_number": 1, "medication_id": str(archived)}]
        },
        headers=headers,
    )
    assert archived_response.status_code == 409
    assert archived_response.json()["error"]["code"] == "medication_archived"
    assert _box(client, profile_id, token)["compartments"][0]["medication"] is None


def test_archiving_outside_box_medicine_does_not_set_layout_warning(
    client: TestClient, database_url: str
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    medication_id = insert_medication(database_url, profile_id)
    activate_profile(database_url, profile_id)

    archived = client.delete(
        f"{API}/care-profiles/{profile_id}/medications/{medication_id}",
        headers=bearer(token),
    )

    assert archived.status_code == 200, archived.text
    assert _box(client, profile_id, token)["layout_ack_required"] is False
    assert (
        fetch_rows(
            database_url,
            "SELECT count(*) AS total FROM audit_logs "
            "WHERE action = 'pill_box.layout_changed'",
        )[0]["total"]
        == 0
    )


def test_active_manager_can_acknowledge_layout_change(
    client: TestClient, database_url: str
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    medication_id = insert_medication(database_url, profile_id)
    activate_profile(database_url, profile_id)
    changed = client.put(
        f"{API}/care-profiles/{profile_id}/pill-box/layout",
        json={
            "assignments": [
                {"compartment_number": 1, "medication_id": str(medication_id)}
            ]
        },
        headers=bearer(token),
    )
    assert changed.status_code == 200
    assert changed.json()["layout_ack_required"] is True

    acknowledged = client.post(
        f"{API}/care-profiles/{profile_id}/pill-box/acknowledge-layout",
        headers=bearer(token),
    )
    assert acknowledged.status_code == 200, acknowledged.text
    assert acknowledged.json()["layout_ack_required"] is False
    assert acknowledged.json()["layout_acknowledged_by"] == {
        "actor_type": "companion",
        "id": str(
            fetch_rows(
                database_url,
                "SELECT user_id FROM companion_links "
                "WHERE care_profile_id = CAST(:profile_id AS uuid)",
                profile_id=profile_id,
            )[0]["user_id"]
        ),
    }


def test_concurrent_layout_replacements_preserve_unique_compartment(
    client: TestClient, database_url: str
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    first = insert_medication(database_url, profile_id)
    second = insert_medication(database_url, profile_id, name="داروی دیگر")
    headers = bearer(token)
    payloads = (
        {"assignments": [{"compartment_number": 1, "medication_id": str(first)}]},
        {"assignments": [{"compartment_number": 1, "medication_id": str(second)}]},
    )

    def replace(payload: dict[str, Any]):
        return client.put(
            f"{API}/care-profiles/{profile_id}/pill-box/layout",
            json=payload,
            headers=headers,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(replace, payloads))

    assert [response.status_code for response in responses] == [200, 200]
    rows = fetch_rows(
        database_url,
        "SELECT id, compartment_number FROM medications "
        "WHERE care_profile_id = CAST(:profile_id AS uuid) AND status = 'active'",
        profile_id=profile_id,
    )
    assert sum(row["compartment_number"] == 1 for row in rows) == 1
    assert sum(row["compartment_number"] is None for row in rows) == 1
