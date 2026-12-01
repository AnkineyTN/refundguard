from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import jsonschema
import pytest

from app.client import ApiClient, Settings

REPO = Path(__file__).resolve().parents[3]
VALID = REPO / "contracts" / "examples" / "valid"
BUNDLE = json.loads((REPO / "contracts" / "generated" / "bundle.schema.json").read_text(encoding="utf-8"))

BASE = "https://example.cloudfront.net"
SHOP = "k7m4q2xa"
ENV = {"TK_BASE_URL": BASE, "TK_SELLER_PHONE": "0912345678", "TK_SELLER_PASSWORD": "test-password"}


def example(name: str) -> Any:
    return json.loads((VALID / name).read_text(encoding="utf-8"))


def assert_valid(def_name: str, data: Any) -> None:
    """Validate against `bundle.schema.json#/$defs/<def_name>`."""
    jsonschema.Draft202012Validator({"$ref": f"#/$defs/{def_name}", "$defs": BUNDLE["$defs"]}).validate(data)


def json_response(status: int, body: Any, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(status, json=body, headers=headers)


def error_response(status: int, code: str, retry_after_s: int | None = None) -> httpx.Response:
    details = {} if retry_after_s is None else {"retry_after_s": retry_after_s}
    return json_response(status, {"error": {"code": code, "message_vi": "Lỗi thử.", "details": details}})


def login_ok() -> httpx.Response:
    profile = example("seller_profile.docs.json")
    return json_response(
        200, profile, {"set-cookie": "tk_seller=abc.def; HttpOnly; Secure; SameSite=Lax; Path=/api/seller"}
    )


Handler = Callable[[httpx.Request], httpx.Response]


class Recorder:
    def __init__(self, handler: Handler) -> None:
        self.requests: list[httpx.Request] = []
        self._handler = handler

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self._handler(request)

    def paths(self) -> list[str]:
        return [f"{r.method} {r.url.path}" for r in self.requests]


@pytest.fixture
def make_client() -> Callable[[Handler], tuple[ApiClient, Recorder]]:
    def build(handler: Handler) -> tuple[ApiClient, Recorder]:
        rec = Recorder(handler)
        client = ApiClient(Settings.from_env(ENV, need_seller=True), transport=httpx.MockTransport(rec))
        return client, rec

    return build
