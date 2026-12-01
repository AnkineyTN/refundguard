"""Starting `PipelineFunction` (docs/contracts/api.md section 7).

When the buyer's last beat is done, the API hands the assessment to `PipelineFunction` and does not wait for it: an
asynchronous invoke (`InvocationType=Event`) with `{"shop_id", "request_id"}`. Nothing else goes in the payload, except
(P1) `reassess_item_ids` when the extra beat phase ended with lines to assess again.

- `LambdaPipelineTrigger` is the real one. Lambda keeps an `Event` for a short time and the function runs with
  `MaximumRetryAttempts: 0`, so one `start` is at most one run.
- `RecordingPipelineTrigger` only remembers the payloads. It is what the `local` stage uses, and what tests read to
  see that the right call was made.
- `get_pipeline_trigger` picks one. A deployed stage with no `PIPELINE_FUNCTION_NAME` is a configuration error.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Sequence
from typing import Any, Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.config import ConfigError, Settings, get_settings

LOCAL_STAGE = "local"


class PipelineStartError(Exception):
    """The invoke was refused. The message holds the kind of failure only."""


class PipelineTrigger(Protocol):
    def start(self, shop_id: str, request_id: str, reassess_item_ids: Sequence[str] | None = None) -> None: ...


class RecordingPipelineTrigger:
    """Remembers every `start`, in order, as the payload that would have been sent."""

    def __init__(self) -> None:
        self.invocations: list[dict[str, Any]] = []

    def start(self, shop_id: str, request_id: str, reassess_item_ids: Sequence[str] | None = None) -> None:
        self.invocations.append(_payload(shop_id, request_id, reassess_item_ids))


def _payload(shop_id: str, request_id: str, reassess_item_ids: Sequence[str] | None) -> dict[str, Any]:
    """`{"shop_id", "request_id"}`, plus `reassess_item_ids` (P1) only when there are lines to assess again."""
    payload: dict[str, Any] = {"shop_id": shop_id, "request_id": request_id}
    if reassess_item_ids:
        payload["reassess_item_ids"] = list(reassess_item_ids)
    return payload


class LambdaPipelineTrigger:
    def __init__(self, function_name: str, client: Any) -> None:
        if not function_name:
            raise ConfigError("PIPELINE_FUNCTION_NAME is required on a deployed stage")
        self._function_name = function_name
        self._client = client

    def start(self, shop_id: str, request_id: str, reassess_item_ids: Sequence[str] | None = None) -> None:
        payload = json.dumps(_payload(shop_id, request_id, reassess_item_ids)).encode("utf-8")
        try:
            self._client.invoke(FunctionName=self._function_name, InvocationType="Event", Payload=payload)
        except (BotoCoreError, ClientError) as error:
            raise PipelineStartError(f"the pipeline could not be started ({type(error).__name__})") from None


_CACHE: dict[tuple[str, str, str], PipelineTrigger] = {}
_CACHE_LOCK = threading.Lock()


def reset_cache() -> None:
    """Forget the triggers built so far (tests: a fresh `RecordingPipelineTrigger` each)."""
    with _CACHE_LOCK:
        _CACHE.clear()


def get_pipeline_trigger(settings: Settings | None = None) -> PipelineTrigger:
    settings = settings or get_settings()
    local = settings.stage == LOCAL_STAGE
    key = (LOCAL_STAGE if local else settings.stage, settings.pipeline_function_name, settings.aws_region)
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached is not None:
            return cached
        trigger: PipelineTrigger
        if local:
            trigger = RecordingPipelineTrigger()
        else:
            if not settings.pipeline_function_name:
                raise ConfigError(f"PIPELINE_FUNCTION_NAME is empty on stage {settings.stage!r}")
            config = Config(connect_timeout=3, read_timeout=5, retries={"max_attempts": 3, "mode": "standard"})
            client: Any = boto3.client("lambda", region_name=settings.aws_region, config=config)
            trigger = LambdaPipelineTrigger(settings.pipeline_function_name, client)
        _CACHE[key] = trigger
        return trigger
