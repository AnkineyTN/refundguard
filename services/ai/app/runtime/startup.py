"""Start-up of the AI function, once per container (docs/contracts/infra.md sections 3 and 6).

``start(env)`` reads the configuration, fetches the Anthropic key from SSM when ``LLM_PROVIDER=anthropic`` and builds
the runner and the frame reader. The key goes straight to ``build_llm_runner(api_key=...)``: never into
``os.environ``, a log line or a response (AGENTS.md rule 10).

``LazyRuntime`` runs ``start`` on the first request. A failed start is logged once and is not remembered, so the
next request tries again, while every request until then answers ``internal_error``.
"""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import boto3

from app.challenge.builder import high_value_threshold_vnd
from app.check_beat import FrameReader
from app.llm.errors import LLMConfigError
from app.llm.factory import build_llm_runner
from app.llm.runner import LLMRunner
from app.runtime.frames import FrameReadError, S3FrameReader

logger = logging.getLogger(__name__)

QUIET_LOGGERS = ("botocore", "boto3", "urllib3")
DEFAULT_LOG_LEVEL = "INFO"


def configure_logging() -> None:
    """Pin the AWS client loggers to WARNING whatever ``LOG_LEVEL`` is, and set the level of the ``app`` logger.

    botocore logs SSM response bodies at DEBUG, so those loggers never leave WARNING. The root logger of Lambda sits
    at WARNING and would drop the ``ai_request`` line that measures cold start and latency, so ``app`` follows
    ``LOG_LEVEL`` (default INFO).
    """
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
    level = logging.getLevelName((os.environ.get("LOG_LEVEL") or DEFAULT_LOG_LEVEL).strip().upper())
    logging.getLogger("app").setLevel(level if isinstance(level, int) else logging.INFO)


configure_logging()

ClientFactory = Callable[[str], Any]
"""``client_factory("s3")`` and ``client_factory("ssm")`` give a boto3 client; tests pass one over moto."""


class NoMediaFrames:
    """The frame reader of a start without a media bucket (``fake`` provider): every read fails."""

    def read(self, s3_key: str) -> bytes:
        raise FrameReadError("no media bucket is configured")


class StartupError(Exception):
    """A configuration mistake. The message names the variable, never a value."""


@dataclass(frozen=True)
class AiRuntime:
    runner: LLMRunner
    frames: FrameReader


def _required(env: Mapping[str, str], name: str) -> str:
    value = (env.get(name) or "").strip()
    if not value:
        raise StartupError(f"{name} is not set")
    return value


def _default_client(service: str) -> Any:
    return boto3.client(service)  # type: ignore[call-overload]


def start(env: Mapping[str, str], *, client_factory: ClientFactory | None = None) -> AiRuntime:
    """Build the runner and the frame reader from ``env``. Raises on any configuration mistake."""
    configure_logging()
    make_client = client_factory if client_factory is not None else _default_client
    provider = _required(env, "LLM_PROVIDER").lower()
    high_value_threshold_vnd(env)  # a bad HIGH_VALUE_ORDER_VND fails now, not on the first classify

    frames: FrameReader
    if provider == "anthropic":
        bucket = _required(env, "MEDIA_BUCKET")
        parameter = _required(env, "ANTHROPIC_KEY_PARAM")
        response = make_client("ssm").get_parameter(Name=parameter, WithDecryption=True)
        api_key = str(response["Parameter"]["Value"])
        runner = build_llm_runner(env, api_key=api_key)
        frames = S3FrameReader(bucket, make_client("s3"))
    else:
        runner = build_llm_runner(env)  # fake (or an error for an unknown provider): no SSM, no S3
        frames = NoMediaFrames()
    return AiRuntime(runner=runner, frames=frames)


class LazyRuntime:
    def __init__(self, factory: Callable[[], AiRuntime]) -> None:
        self._factory = factory
        self._runtime: AiRuntime | None = None
        self._lock = threading.Lock()

    def get(self) -> AiRuntime | None:
        """The started runtime, or ``None`` when start-up failed (logged here, without any secret value)."""
        with self._lock:
            if self._runtime is None:
                try:
                    self._runtime = self._factory()
                except StartupError as error:
                    logger.error("startup_failed: configuration error: %s", error)
                except LLMConfigError:
                    logger.error("startup_failed: invalid LLM configuration")
                except Exception as error:  # noqa: BLE001  SSM, boto3, a bad HIGH_VALUE_ORDER_VND: the type is enough to find it
                    logger.error("startup_failed: %s", type(error).__name__)
            return self._runtime
