"""Adapter between an API Gateway HTTP API event (payload v2) and the app.

`Request.from_event` reads the event; `Response.to_lambda` writes the answer. Also here: the buyer's IP address,
JSON body parsing, and the session-cookie builders. Nothing in this module touches AWS.
"""

from __future__ import annotations

import base64
import binascii
import ipaddress
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from json import dumps as _dumps
from typing import Any

from pydantic import BaseModel, ValidationError

from app.errors import HttpError, body_invalid, fields_from_validation_error, validation_failed
from app.schemas.contract_json import to_contract_json

JSON_CONTENT_TYPE = "application/json; charset=utf-8"
VIEWER_ADDRESS_HEADER = "cloudfront-viewer-address"
CACHE_CONTROL_HEADER = "Cache-Control"
NO_STORE = "no-store"


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


# ------------------------------------------------------------------------------------------ client IP


def _normalize_ip(candidate: str) -> str | None:
    try:
        return ipaddress.ip_address(candidate).compressed
    except ValueError:
        return None


def parse_viewer_address(value: str) -> str | None:
    """The IP in a `CloudFront-Viewer-Address` value, without the port, or None if there is none.

    CloudFront always appends the source port: `1.2.3.4:5678`, `[2001:db8::1]:5678`, or a bare `2001:db8::1:5678`.
    In the bare IPv6 form a short port such as `:443` is also a valid last group of the address, so a trailing
    `:<digits>` is taken as the port whenever what precedes it is an address. Values without a port (`1.2.3.4`,
    `2001:db8::1`, `::1`) are accepted too. The result is normalized, so one client always yields one string;
    keeping the port would give every request its own "IP" and defeat the lookup lock (AGENTS.md rule 7).
    """
    text = value.strip()
    if text.startswith("["):
        end = text.find("]")
        return _normalize_ip(text[1:end]) if end > 0 else None
    colons = text.count(":")
    if colons == 0:  # IPv4 without a port
        return _normalize_ip(text)
    if colons == 1:  # IPv4:port
        return _normalize_ip(text.partition(":")[0])
    head, _, port = text.rpartition(":")  # bare IPv6: the last group is the port when it is all digits
    if port.isdigit() and int(port) <= 65535:
        without_port = _normalize_ip(head)
        if without_port is not None:
            return without_port
    return _normalize_ip(text)  # bare IPv6 without a port


def resolve_client_ip(event: Mapping[str, Any]) -> str | None:
    """The buyer's IP: `CloudFront-Viewer-Address`, else `requestContext.http.sourceIp`, else None.

    Behind CloudFront, `sourceIp` is the CloudFront edge, so the header is the one that identifies the buyer.
    """
    headers = {str(name).lower(): str(value) for name, value in _mapping(event.get("headers")).items()}
    viewer = headers.get(VIEWER_ADDRESS_HEADER)
    if viewer:
        parsed = parse_viewer_address(viewer)
        if parsed is not None:
            return parsed
    source = _mapping(_mapping(event.get("requestContext")).get("http")).get("sourceIp")
    return _normalize_ip(str(source).strip()) if source else None


# --------------------------------------------------------------------------------------------- cookies


def _parse_cookies(listed: object, header: str | None) -> dict[str, str]:
    """Cookies from the v2 `cookies` list, then from a `cookie` header if a caller sends one. First one wins."""
    chunks: list[str] = []
    if isinstance(listed, Sequence) and not isinstance(listed, str):
        chunks.extend(str(item) for item in listed)
    if header:
        chunks.append(header)
    cookies: dict[str, str] = {}
    for chunk in chunks:
        for pair in chunk.split(";"):
            name, separator, value = pair.partition("=")
            name, value = name.strip(), value.strip()
            if not separator or not name:
                continue
            if len(value) >= 2 and value[0] == value[-1] == '"':
                value = value[1:-1]
            cookies.setdefault(name, value)
    return cookies


_COOKIE_NAME = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")  # RFC 6265 token
_COOKIE_VALUE = re.compile(r"[\x21\x23-\x2b\x2d-\x3a\x3c-\x5b\x5d-\x7e]*")  # RFC 6265 cookie-octet
_COOKIE_PATH = re.compile(r"/[\x20-\x3a\x3c-\x7e]*")  # printable, no ";"
_COOKIE_ATTRIBUTES = "HttpOnly; Secure; SameSite=Lax"  # docs/contracts/api.md section 2


def _check_cookie(name: str, value: str, path: str) -> None:
    if not _COOKIE_NAME.fullmatch(name):
        raise ValueError("invalid cookie name")
    if not _COOKIE_VALUE.fullmatch(value):
        raise ValueError("invalid cookie value")
    if not _COOKIE_PATH.fullmatch(path):
        raise ValueError("invalid cookie path")


def session_cookie(name: str, value: str, *, path: str, max_age_s: int) -> str:
    """A `Set-Cookie` value for tk_seller / tk_buyer: HttpOnly, Secure, SameSite=Lax, scoped to `path`."""
    _check_cookie(name, value, path)
    if max_age_s < 0:
        raise ValueError("max_age_s must not be negative")
    return f"{name}={value}; Max-Age={max_age_s}; Path={path}; {_COOKIE_ATTRIBUTES}"


def expired_cookie(name: str, *, path: str) -> str:
    """A `Set-Cookie` value that removes the cookie (it must use the same `path` it was set with)."""
    _check_cookie(name, "", path)
    return f"{name}=; Max-Age=0; Expires=Thu, 01 Jan 1970 00:00:00 GMT; Path={path}; {_COOKIE_ATTRIBUTES}"


# -------------------------------------------------------------------------------------------- Request


@dataclass(frozen=True, slots=True)
class Request:
    """One API Gateway request. Header names are lower-case. `path_params` is filled in by the router."""

    method: str
    path: str
    headers: Mapping[str, str] = field(default_factory=dict)
    query: Mapping[str, str] = field(default_factory=dict)
    cookies: Mapping[str, str] = field(default_factory=dict)
    path_params: Mapping[str, str] = field(default_factory=dict)
    client_ip: str | None = None
    raw_body: str = ""
    body_is_base64: bool = False

    @classmethod
    def from_event(cls, event: Mapping[str, Any]) -> Request:
        http = _mapping(_mapping(event.get("requestContext")).get("http"))
        headers = {str(name).lower(): str(value) for name, value in _mapping(event.get("headers")).items()}
        return cls(
            method=str(http.get("method") or "").upper(),
            path=str(event.get("rawPath") or http.get("path") or "/"),
            headers=headers,
            query={str(name): str(value) for name, value in _mapping(event.get("queryStringParameters")).items()},
            cookies=_parse_cookies(event.get("cookies"), headers.get("cookie")),
            client_ip=resolve_client_ip(event),
            raw_body=str(event.get("body") or ""),
            body_is_base64=bool(event.get("isBase64Encoded")),
        )

    def header(self, name: str) -> str | None:
        return self.headers.get(name.lower())

    def body_bytes(self) -> bytes:
        """The body, base64-decoded if API Gateway encoded it. A body that cannot be read is a 400."""
        if not self.raw_body:
            return b""
        try:
            if self.body_is_base64:
                return base64.b64decode(self.raw_body, validate=True)
            return self.raw_body.encode("utf-8")
        except (binascii.Error, UnicodeEncodeError):
            raise body_invalid("Nội dung gửi lên không đọc được.") from None

    def parse_body[M: BaseModel](self, model: type[M]) -> M:
        """Parse the JSON body into `model` (types are strict, unknown fields are refused).

        Anything wrong is `400 validation_failed` with `details.fields`. The API takes JSON only (api.md section 2,
        CSRF), so another content type is refused too.
        """
        media_type = self.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if media_type != "application/json":
            raise body_invalid("Nội dung phải gửi dạng JSON (Content-Type: application/json).")
        raw = self.body_bytes()
        if not raw:
            raise body_invalid("Thiếu nội dung yêu cầu.")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise body_invalid("Nội dung gửi lên không phải văn bản UTF-8.") from None
        try:
            return model.model_validate_json(text, strict=True)
        except ValidationError as error:
            raise validation_failed(fields_from_validation_error(error)) from None


# ------------------------------------------------------------------------------------------- Response


@dataclass(frozen=True, slots=True)
class Response:
    """What a route returns. `to_lambda` turns it into the API Gateway proxy result."""

    status: int
    body: str = ""
    headers: Mapping[str, str] = field(default_factory=dict)
    cookies: Sequence[str] = ()

    @classmethod
    def json(
        cls,
        model: BaseModel,
        status: int = 200,
        *,
        cookies: Sequence[str] = (),
        headers: Mapping[str, str] | None = None,
    ) -> Response:
        """A JSON response built from a contract model, in the wire form (unset optional fields left out)."""
        body = _dumps(to_contract_json(model), ensure_ascii=False, separators=(",", ":"))
        return cls(status, body, {"Content-Type": JSON_CONTENT_TYPE, **(headers or {})}, tuple(cookies))

    @classmethod
    def no_content(cls, *, cookies: Sequence[str] = (), headers: Mapping[str, str] | None = None) -> Response:
        return cls(204, "", dict(headers or {}), tuple(cookies))

    @classmethod
    def from_error(cls, error: HttpError) -> Response:
        return cls.json(error.response_model, error.status)

    def to_lambda(self) -> dict[str, Any]:
        """The proxy result. Every answer is `Cache-Control: no-store`, whatever the route set (F2b).

        WebKit treats a `410` without cache headers as fresh for 365 days, so Safari replayed an old
        `410 session_expired` to every capture page. API answers are per buyer and per moment: none may be kept.
        """
        headers = {name: value for name, value in self.headers.items() if name.lower() != "cache-control"}
        headers[CACHE_CONTROL_HEADER] = NO_STORE
        result: dict[str, Any] = {"statusCode": self.status, "headers": headers, "body": self.body}
        if self.cookies:
            result["cookies"] = list(self.cookies)
        return result
