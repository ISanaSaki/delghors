from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.errors import AppError, register_error_handlers


class Payload(BaseModel):
    count: int


@pytest.fixture()
def probe_client() -> Iterator[TestClient]:
    probe = FastAPI()
    register_error_handlers(probe)

    @probe.get("/boom")
    async def boom() -> dict[str, str]:
        raise RuntimeError("secret internal detail")

    @probe.get("/app-error")
    async def app_error() -> dict[str, str]:
        raise AppError(409, "dose_snoozed", "این نوبت جابه‌جا شده است.", {"id": "d1"})

    @probe.post("/validate")
    async def validate(payload: Payload) -> dict[str, int]:
        return {"count": payload.count}

    with TestClient(probe, raise_server_exceptions=False) as client:
        yield client


def test_app_error_uses_unified_envelope(probe_client: TestClient) -> None:
    response = probe_client.get("/app-error")

    assert response.status_code == 409
    assert response.json() == {
        "error": {
            "code": "dose_snoozed",
            "message": "این نوبت جابه‌جا شده است.",
            "details": {"id": "d1"},
        }
    }


def test_validation_error_maps_to_422_with_field_details(
    probe_client: TestClient,
) -> None:
    response = probe_client.post("/validate", json={})

    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "validation_error"
    assert body["message"] == "اطلاعات واردشده معتبر نیست."
    assert body["details"] == [
        {
            "field": "count",
            "code": "missing",
            "message": "این فیلد الزامی است.",
        }
    ]


def test_validation_type_error_maps_to_422(probe_client: TestClient) -> None:
    response = probe_client.post("/validate", json={"count": "abc"})

    assert response.status_code == 422
    detail = response.json()["error"]["details"][0]
    assert detail["field"] == "count"
    assert detail["code"] == "int_parsing"
    assert detail["message"] == "مقدار باید عدد صحیح باشد."


def test_malformed_json_maps_to_400(probe_client: TestClient) -> None:
    response = probe_client.post(
        "/validate",
        content="{not json",
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 400
    body = response.json()["error"]
    assert body["code"] == "validation_error"
    assert body["details"] == [
        {
            "field": "body",
            "code": "json_invalid",
            "message": "ساختار JSON نامعتبر است.",
        }
    ]


def test_method_not_allowed_uses_envelope(probe_client: TestClient) -> None:
    response = probe_client.get("/validate")

    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"
    assert response.json()["error"]["details"] is None


def test_unexpected_error_hides_internal_details(
    probe_client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    response = probe_client.get("/boom")

    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "internal_error",
            "message": "خطای داخلی سرور.",
            "details": None,
        }
    }
    assert "secret internal detail" not in response.text
    assert "secret internal detail" not in caplog.text
