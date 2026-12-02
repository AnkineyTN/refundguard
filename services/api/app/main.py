"""Lambda entry point: `app.main.handler` (docs/contracts/infra.md section 3).

API Gateway sends a payload v2 event; the handler checks the origin secret, finds the route, runs it and returns
`{"statusCode", "headers", "body"}` (plus `"cookies"` when a route sets any). It never raises: an `HttpError` becomes
its own response and anything else becomes `500 internal_error`.
"""

from __future__ import annotations

import hmac
import json
import logging
import traceback
from collections.abc import Callable
from dataclasses import replace
from pathlib import PurePath
from typing import Any

from botocore.exceptions import ClientError

from app import deadline
from app.config import ConfigError, get_settings
from app.errors import HttpError, forbidden, internal_error, not_found
from app.gateway import Request, Response
from app.router import Router
from app.routes import build_router

logger = logging.getLogger(__name__)

ORIGIN_VERIFY_HEADER = "x-origin-verify"
_MAX_LOGGED_FRAMES = 12

LambdaHandler = Callable[[dict[str, Any], object], dict[str, Any]]


LOCAL_STAGE = "local"


def _verify_origin(request: Request, secret: str, stage: str) -> None:
    """CloudFront adds `X-Origin-Verify`; a call that skips CloudFront lacks it.

    An empty secret turns the check off on the local stage only. On a deployed stage it is a configuration error, so
    every request fails closed (500) instead of leaving API Gateway open to direct calls.
    """
    if not secret:
        if stage == LOCAL_STAGE:
            return
        raise ConfigError(f"ORIGIN_VERIFY_SECRET is empty on stage {stage!r}; refusing every request")
    provided = request.header(ORIGIN_VERIFY_HEADER) or ""
    # Bytes, so a header with non-ASCII characters is a mismatch instead of a TypeError.
    if not hmac.compare_digest(provided.encode("utf-8", "surrogatepass"), secret.encode("utf-8")):
        raise forbidden()


def _frames(error: BaseException) -> list[str]:
    """`dir/file.py:line:function` for the innermost frames. No source lines, no values, no exception text."""
    return [
        f"{'/'.join(PurePath(frame.filename).parts[-2:])}:{frame.lineno}:{frame.name}"
        for frame in traceback.extract_tb(error.__traceback__)[-_MAX_LOGGED_FRAMES:]
    ]


def _log_unhandled(error: Exception, method: str, route: str | None, context: object) -> None:
    """One JSON line that says what failed and where, and nothing a buyer or seller typed.

    The exception message is left out because it can quote a name or phone number (Pydantic's does). Two kinds of
    message are safe and useful, so they are kept: the AWS error code, and our own ConfigError text.
    """
    request_id = getattr(context, "aws_request_id", None)
    entry: dict[str, Any] = {
        "event": "unhandled_error",
        "exc_type": type(error).__name__,
        "method": method,
        "route": route,  # the template such as /api/buyer/shops/{shop_id}, never the concrete path
        "aws_request_id": None if request_id is None else str(request_id),
        "frames": _frames(error),
    }
    if isinstance(error, ClientError):
        entry["aws_error_code"] = error.response.get("Error", {}).get("Code")
    if isinstance(error, ConfigError):
        entry["detail"] = str(error)
    logger.error(json.dumps(entry, ensure_ascii=False))


def _log_http_error(error: HttpError, method: str, route: str | None) -> None:
    """A 5xx answer that was planned (for example 502 ai_unavailable) is still worth one line: status and code only."""
    entry = {"event": "http_error", "status": error.status, "code": error.code.value, "method": method, "route": route}
    logger.warning(json.dumps(entry))


def create_handler(router: Router) -> LambdaHandler:
    def handler(event: dict[str, Any], context: object) -> dict[str, Any]:
        method = ""
        route: str | None = None
        token = deadline.start(context)  # the time this invocation has left, for code that must not outlive it
        try:
            settings = get_settings()
            request = Request.from_event(event)
            method = request.method
            _verify_origin(request, settings.origin_verify_secret, settings.stage)
            match = router.resolve(request.method, request.path)
            if match is None:
                raise not_found()
            route = match.route.pattern
            response = match.route.handler(replace(request, path_params=match.params))
            if not isinstance(response, Response):
                raise TypeError("a route must return a Response")
        except HttpError as error:
            if error.status >= 500:
                _log_http_error(error, method, route)
            response = Response.from_error(error)
        except Exception as error:  # noqa: BLE001  the last line of defence: nothing may escape as a Lambda error
            _log_unhandled(error, method, route, context)
            response = Response.from_error(internal_error())
        finally:
            deadline.finish(token)
        return response.to_lambda()

    return handler


handler = create_handler(build_router())
