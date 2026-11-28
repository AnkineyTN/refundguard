"""Build API Gateway HTTP API (payload v2) events and read Lambda responses in tests."""

from __future__ import annotations

import base64
import json
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlencode


def api_event(
    method: str,
    path: str,
    *,
    body: Any = None,
    headers: Mapping[str, str] | None = None,
    query: Mapping[str, str] | None = None,
    cookies: Sequence[str] = (),
    source_ip: str = "203.0.113.9",
    viewer_address: str | None = None,
    base64_body: bool = False,
) -> dict[str, Any]:
    """An event as API Gateway sends it for `ANY /api/{proxy+}`: header names are lower-case.

    A dict or list `body` is sent as JSON with a JSON content type; a str is sent as is.
    """
    all_headers: dict[str, str] = {
        "host": "abc123.execute-api.ap-southeast-1.amazonaws.com",
        "user-agent": "pytest",
    }
    raw_body: str | None = None
    if isinstance(body, str):
        raw_body = body
    elif body is not None:
        raw_body = json.dumps(body, ensure_ascii=False)
        all_headers["content-type"] = "application/json"
    if viewer_address is not None:
        all_headers["cloudfront-viewer-address"] = viewer_address
    for name, value in (headers or {}).items():
        all_headers[name.lower()] = value
    is_base64 = False
    if raw_body is not None and base64_body:
        raw_body = base64.b64encode(raw_body.encode("utf-8")).decode("ascii")
        is_base64 = True

    event: dict[str, Any] = {
        "version": "2.0",
        "routeKey": "ANY /api/{proxy+}",
        "rawPath": path,
        "rawQueryString": urlencode(query or {}),
        "headers": all_headers,
        "requestContext": {
            "accountId": "123456789012",
            "apiId": "abc123",
            "domainName": "abc123.execute-api.ap-southeast-1.amazonaws.com",
            "http": {
                "method": method,
                "path": path,
                "protocol": "HTTP/1.1",
                "sourceIp": source_ip,
                "userAgent": "pytest",
            },
            "requestId": "req-1",
            "routeKey": "ANY /api/{proxy+}",
            "stage": "$default",
        },
        "pathParameters": {"proxy": path.removeprefix("/api/")},
        "isBase64Encoded": is_base64,
    }
    if query:
        event["queryStringParameters"] = dict(query)
    if cookies:
        event["cookies"] = list(cookies)
    if raw_body is not None:
        event["body"] = raw_body
    return event


def json_body(response: Mapping[str, Any]) -> Any:
    """Parse the JSON body of a Lambda proxy response."""
    return json.loads(response["body"])


def error_code(response: Mapping[str, Any]) -> str:
    """The `error.code` of an error response."""
    code = json_body(response)["error"]["code"]
    assert isinstance(code, str)
    return code
