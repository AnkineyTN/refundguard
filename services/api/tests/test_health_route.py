"""GET /api/health (docs/contracts/api.md; contracts api-common.schema.json#/$defs/health)."""

from __future__ import annotations

import pytest

from app.main import handler
from tests.contract_schema import assert_matches_schema
from tests.events import api_event, error_code, json_body


def test_health_is_200_and_matches_the_contract() -> None:
    response = handler(api_event("GET", "/api/health"), None)
    assert response["statusCode"] == 200
    assert response["headers"]["Content-Type"] == "application/json; charset=utf-8"
    assert json_body(response) == {"status": "ok", "version": "0.1.0"}
    assert_matches_schema("health", json_body(response))


def test_version_comes_from_app_version(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_VERSION", "2026.11.29-abc1234")
    response = handler(api_event("GET", "/api/health"), None)
    assert json_body(response)["version"] == "2026.11.29-abc1234"
    assert_matches_schema("health", json_body(response))


def test_a_very_long_version_still_matches_the_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_VERSION", "v" * 100)
    assert_matches_schema("health", json_body(handler(api_event("GET", "/api/health"), None)))


def test_health_needs_no_cookie_and_no_database() -> None:
    # No moto here and sockets are blocked: a health check that touched DynamoDB would fail.
    assert handler(api_event("GET", "/api/health"), None)["statusCode"] == 200


def test_health_only_answers_get() -> None:
    response = handler(api_event("POST", "/api/health", body={}), None)
    assert response["statusCode"] == 404
    assert error_code(response) == "not_found"
