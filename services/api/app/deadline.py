"""The time one Lambda invocation has left, as the handler saw it when the invocation began.

`create_handler` calls `start(context)` first and `finish(token)` last. In between, code that must not outlive the
invocation (the second SMTP attempt of `mailer`) asks `remaining_s()`. The value is read from
`context.get_remaining_time_in_millis()`, so it counts the cold start and every step before the question.

Without a context (a test, a local run) there is no deadline and `remaining_s()` is `None`; the caller then keeps
its own estimate. The deadline lives in a `ContextVar` and is reset after every invocation, so the next invocation
on the same Lambda container never sees an old one.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from contextvars import ContextVar, Token

monotonic: Callable[[], float] = time.monotonic

_deadline: ContextVar[float | None] = ContextVar("invocation_deadline", default=None)


def start(context: object) -> Token[float | None]:
    """Record the end of this invocation, or no deadline when `context` cannot say how much time is left."""
    getter = getattr(context, "get_remaining_time_in_millis", None)
    deadline: float | None = None
    if callable(getter):
        try:
            deadline = monotonic() + int(getter()) / 1000.0
        except Exception:  # noqa: BLE001  a context that cannot answer is the same as no context
            deadline = None
    return _deadline.set(deadline)


def finish(token: Token[float | None]) -> None:
    """Forget the deadline of the invocation that is ending."""
    _deadline.reset(token)


def remaining_s() -> float | None:
    """Seconds left in this invocation, or `None` when no deadline was recorded."""
    deadline = _deadline.get()
    return None if deadline is None else deadline - monotonic()
