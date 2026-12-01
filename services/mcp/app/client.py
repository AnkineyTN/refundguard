"""One HTTP client for the Thật Không? API. Keeps the seller cookie in memory only."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from http.cookies import CookieError, SimpleCookie
from typing import Any

import httpx

SELLER_COOKIE = "tk_seller"
TIMEOUT_S = 30.0


class ToolError(Exception):
    """An error the tool returns to the agent as data; it never crashes the server."""

    def __init__(self, code: str, message_vi: str, retry_after_s: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.message_vi = message_vi
        self.retry_after_s = retry_after_s

    def to_result(self) -> dict[str, Any]:
        result: dict[str, Any] = {"error": self.code, "message_vi": self.message_vi}
        if self.retry_after_s is not None:
            result["retry_after_s"] = self.retry_after_s
        return result


@dataclass(frozen=True)
class Settings:
    base_url: str
    seller_phone: str
    seller_password: str = field(repr=False)

    @staticmethod
    def from_env(env: Mapping[str, str], *, need_seller: bool) -> Settings:
        names = ["TK_BASE_URL"] + (["TK_SELLER_PHONE", "TK_SELLER_PASSWORD"] if need_seller else [])
        missing = [n for n in names if not env.get(n, "").strip()]
        if missing:
            raise ToolError(
                "missing_config",
                "Thiếu biến môi trường: " + ", ".join(missing) + ". Đặt chúng trong cấu hình MCP rồi thử lại.",
            )
        return Settings(
            base_url=env["TK_BASE_URL"].strip().rstrip("/"),
            seller_phone=env.get("TK_SELLER_PHONE", "").strip(),
            seller_password=env.get("TK_SELLER_PASSWORD", ""),
        )


def _error_from(resp: httpx.Response) -> ToolError:
    code, message, retry = "internal_error", "Máy chủ gặp lỗi.", None
    try:
        err = resp.json()["error"]
        code = str(err["code"])
        message = str(err.get("message_vi") or message)
        raw = (err.get("details") or {}).get("retry_after_s")
        retry = raw if isinstance(raw, int) else None
    except (ValueError, KeyError, TypeError, AttributeError):
        code = f"http_{resp.status_code}"
    return ToolError(code, message, retry)


class ApiClient:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._settings = settings
        self._http = httpx.AsyncClient(base_url=settings.base_url, timeout=TIMEOUT_S, transport=transport)
        self._seller_cookie: str | None = None  # memory only, never written to disk

    @property
    def base_url(self) -> str:
        return self._settings.base_url

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            return await self._http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise ToolError("network_error", f"Không gọi được máy chủ ({type(exc).__name__}).") from exc

    async def buyer_post(self, path: str, body: dict[str, Any]) -> Any:
        resp = await self._send("POST", path, json=body)
        if resp.status_code >= 400:
            raise _error_from(resp)
        return resp.json()

    async def _login(self) -> None:
        resp = await self._send(
            "POST",
            "/api/seller/login",
            json={"phone": self._settings.seller_phone, "password": self._settings.seller_password},
        )
        if resp.status_code >= 400:
            self._seller_cookie = None
            raise _error_from(resp)
        # Read the cookie by hand: it is Secure and path-scoped, so a jar would drop it on plain http.
        for header in resp.headers.get_list("set-cookie"):
            try:
                jar: SimpleCookie = SimpleCookie()
                jar.load(header)
            except CookieError:
                continue
            if SELLER_COOKIE in jar:
                self._seller_cookie = jar[SELLER_COOKIE].value
                return
        raise ToolError("login_failed", "Đăng nhập người bán không trả về phiên làm việc.")

    async def _seller_once(self, method: str, path: str, params: dict[str, str] | None) -> httpx.Response:
        if self._seller_cookie is None:
            await self._login()
        return await self._send(
            method, path, params=params, headers={"Cookie": f"{SELLER_COOKIE}={self._seller_cookie}"}
        )

    async def seller_request(self, method: str, path: str, params: dict[str, str] | None = None) -> Any:
        resp = await self._seller_once(method, path, params)
        if resp.status_code == 401:  # session expired or rejected: log in again, once
            self._seller_cookie = None
            resp = await self._seller_once(method, path, params)
        if resp.status_code >= 400:
            raise _error_from(resp)
        return resp.json()
