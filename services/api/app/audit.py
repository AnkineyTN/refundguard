"""One line of the audit log (docs/contracts/data.md `audit_log`).

`record` writes `{request_id, at_event, shop_id, at, actor, action, detail_vi}`. `at_event` is `<at>#<ULID>`, so the
rows of one request sort by time and two events in the same millisecond never collide. `detail_vi` is a fixed
Vietnamese sentence the caller chooses: it never holds a name, an email or a phone number (data.md section 4).
"""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime, timedelta

from app import clock, db, ids
from app.schemas.generated import LogAction, LogActor

logger = logging.getLogger(__name__)

MAX_DETAIL_LENGTH = 300  # contracts: LogEntry.detail_vi

_lock = threading.Lock()
_last_ms = 0


def _next_moment() -> datetime:
    """The current time, but never the same millisecond twice in this process.

    Rows of one request sort by t_event; two lines written in one millisecond would otherwise sort by their random
    ULID part and could come out in the wrong order. The clock is nudged forward by a millisecond instead.
    """
    global _last_ms
    with _lock:
        _last_ms = max(int(clock.now().timestamp() * 1000), _last_ms + 1)
        ms = _last_ms
    return datetime.fromtimestamp(ms // 1000, UTC) + timedelta(milliseconds=ms % 1000)


def record(
    shop_id: str,
    request_id: str,
    actor: LogActor | str,
    action: LogAction | str,
    detail_vi: str | None,
) -> None:
    """Write one audit row now."""
    now = _next_moment()
    at = clock.iso_utc(now)
    db.table("audit_log").put_item(
        Item={
            "request_id": request_id,
            "at_event": f"{at}#{ids.new_ulid(int(now.timestamp() * 1000 + 0.5))}",
            "shop_id": shop_id,
            "at": at,
            "actor": LogActor(actor).value,
            "action": LogAction(action).value,
            "detail_vi": None if detail_vi is None else detail_vi[:MAX_DETAIL_LENGTH],
        }
    )


def record_best_effort(
    shop_id: str,
    request_id: str,
    actor: LogActor | str,
    action: LogAction | str,
    detail_vi: str | None,
) -> None:
    """`record` for use after the real work is committed: a failed log line must not turn a success into a 500.

    The failure is logged by type only (an AWS message can quote a key).
    """
    try:
        record(shop_id, request_id, actor, action, detail_vi)
    except Exception as error:  # noqa: BLE001  the audit row is lost, the request is not
        logger.warning("audit_write_failed action=%s type=%s", LogAction(action).value, type(error).__name__)
