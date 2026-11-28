"""X-Origin-Verify (api.md section 2): CloudFront adds a secret header so nobody can call API Gateway directly."""

from __future__ import annotations

import hmac
import logging
from typing import Any

import pytest

from app.main import handler
from tests.contract_schema import assert_matches_schema
from tests.events import api_event, error_code, json_body

SECRET = "origin-secret-0123456789"


@pytest.fixture
def secret(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("ORIGIN_VERIFY_SECRET", SECRET)
    return SECRET


def call(path: str = "/api/health", headers: dict[str, str] | None = None, method: str = "GET") -> dict[str, Any]:
    return handler(api_event(method, path, headers=headers), None)


def test_no_secret_configured_skips_the_check() -> None:
    assert call()["statusCode"] == 200
    assert call(headers={"x-origin-verify": "anything"})["statusCode"] == 200


@pytest.mark.parametrize("stage", ["prod", "dev"])
def test_deployed_stage_without_secret_fails_closed(
    stage: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A deployed stage that forgot the secret must refuse every request instead of leaving the API open."""
    monkeypatch.setenv("STAGE", stage)
    monkeypatch.delenv("ORIGIN_VERIFY_SECRET", raising=False)
    with caplog.at_level(logging.ERROR):
        response = call(headers={"x-origin-verify": "anything"})
    assert response["statusCode"] == 500
    assert error_code(response) == "internal_error"
    assert_matches_schema("api_error_response", json_body(response))
    assert "ORIGIN_VERIFY_SECRET" in caplog.text
    assert call("/api/no/such/path")["statusCode"] == 500  # no route is reachable, not even to probe for a 404


def test_local_stage_without_secret_skips_the_check(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STAGE", "local")
    monkeypatch.delenv("ORIGIN_VERIFY_SECRET", raising=False)
    assert call()["statusCode"] == 200


def test_missing_header_is_forbidden(secret: str) -> None:
    response = call()
    assert response["statusCode"] == 403
    assert error_code(response) == "forbidden"
    assert_matches_schema("api_error_response", json_body(response))


@pytest.mark.parametrize("value", ["", "wrong", SECRET[:-1], SECRET + "x", SECRET.upper(), f" {SECRET}x"])
def test_wrong_header_is_forbidden(secret: str, value: str) -> None:
    response = call(headers={"x-origin-verify": value})
    assert response["statusCode"] == 403
    assert error_code(response) == "forbidden"


def test_right_header_passes(secret: str) -> None:
    assert call(headers={"x-origin-verify": secret})["statusCode"] == 200


def test_header_name_is_case_insensitive(secret: str) -> None:
    assert call(headers={"X-Origin-Verify": secret})["statusCode"] == 200


def test_the_check_comes_before_routing(secret: str) -> None:
    assert call("/api/no/such/path")["statusCode"] == 403
    assert call("/api/no/such/path", {"x-origin-verify": secret})["statusCode"] == 404
    assert call("/api/health", method="POST")["statusCode"] == 403  # even a wrong method does not reveal a 404


def test_non_ascii_header_is_forbidden_not_a_crash(secret: str) -> None:
    assert call(headers={"x-origin-verify": "bí-mật-sai"})["statusCode"] == 403


def test_non_ascii_secret_works(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORIGIN_VERIFY_SECRET", "bí-mật")
    assert call(headers={"x-origin-verify": "bí-mật"})["statusCode"] == 200
    assert call(headers={"x-origin-verify": "bi-mat"})["statusCode"] == 403


def test_compares_with_hmac_compare_digest(secret: str, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[Any, Any]] = []
    real = hmac.compare_digest

    def spy(a: Any, b: Any) -> bool:
        calls.append((a, b))
        return real(a, b)

    monkeypatch.setattr(hmac, "compare_digest", spy)
    assert call(headers={"x-origin-verify": secret})["statusCode"] == 200
    assert call(headers={"x-origin-verify": "nope"})["statusCode"] == 403
    assert len(calls) == 2
    assert calls[0] == (SECRET.encode(), SECRET.encode())


def test_the_secret_is_never_echoed_or_logged(secret: str, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        response = call(headers={"x-origin-verify": "wrong-guess"})
    assert SECRET not in response["body"]
    assert "wrong-guess" not in response["body"]
    assert SECRET not in caplog.text and "wrong-guess" not in caplog.text
