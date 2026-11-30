"""Start-up: the key comes from SSM once per container and goes nowhere else (AGENTS.md rule 10)."""

from __future__ import annotations

import json
import logging
import os
from typing import Any

import boto3
import pytest
from moto import mock_aws

from app import entrypoint
from app.runtime import LazyRuntime, start
from app.runtime.startup import configure_logging
from tests.entrypoint.helpers import check_beat_request, classify_request

API_KEY = "sk-ant-test-0123456789-SECRET"
KEY_PARAM = "/thatkhong/dev/anthropic-api-key"
BUCKET = "thatkhong-dev-media"
REGION = "ap-southeast-2"

ANTHROPIC_ENV = {
    "LLM_PROVIDER": "anthropic",
    "LLM_FAST_MODEL": "claude-haiku-5-5",
    "LLM_STRONG_MODEL": "claude-sonnet-5-5",
    "ANTHROPIC_KEY_PARAM": KEY_PARAM,
    "MEDIA_BUCKET": BUCKET,
    "HIGH_VALUE_ORDER_VND": "1000000",
}
FAKE_ENV = {"LLM_PROVIDER": "fake", "MEDIA_BUCKET": BUCKET}
BAD_REQUEST = {"mode": "nope"}  # answered as bad_input without any model call: proves the function started


class CountingFactory:
    """``client_factory`` over moto that counts the calls to SSM ``GetParameter`` and lists the clients it made."""

    def __init__(self) -> None:
        self.ssm_reads = 0
        self.services: list[str] = []

    def __call__(self, service: str) -> Any:
        self.services.append(service)
        client = boto3.client(service, region_name=REGION)  # type: ignore[call-overload]
        if service == "ssm":
            client.meta.events.register("before-call.ssm.GetParameter", self._count)
        return client

    def _count(self, **_kwargs: Any) -> None:
        self.ssm_reads += 1


@pytest.fixture
def aws() -> Any:
    with mock_aws():
        ssm = boto3.client("ssm", region_name=REGION)
        ssm.put_parameter(Name=KEY_PARAM, Value=API_KEY, Type="SecureString")
        yield


def install(monkeypatch: pytest.MonkeyPatch, env: dict[str, str], factory: CountingFactory) -> None:
    monkeypatch.setattr(entrypoint, "RUNTIME", LazyRuntime(lambda: start(env, client_factory=factory)))


def test_ssm_is_read_once_for_two_requests(aws: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    factory = CountingFactory()
    install(monkeypatch, ANTHROPIC_ENV, factory)

    first = entrypoint.handler(BAD_REQUEST, None)
    second = entrypoint.handler(BAD_REQUEST, None)

    assert first["error"]["code"] == second["error"]["code"] == "bad_input"
    assert factory.ssm_reads == 1


def test_the_key_is_nowhere_but_in_the_runner(
    aws: Any, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    install(monkeypatch, ANTHROPIC_ENV, CountingFactory())

    responses = [entrypoint.handler(BAD_REQUEST, None), entrypoint.handler(classify_request() | {"mode": "x"}, None)]

    assert API_KEY not in repr(responses)
    assert API_KEY not in caplog.text
    assert not any(API_KEY in value for value in os.environ.values())
    assert "ANTHROPIC_API_KEY" not in os.environ
    assert "TK_ANTHROPIC_API_KEY" not in os.environ


def test_the_ssm_parameter_is_read_with_decryption(aws: Any) -> None:
    seen: list[dict[str, Any]] = []

    class Spy(CountingFactory):
        def __call__(self, service: str) -> Any:
            client = super().__call__(service)
            if service == "ssm":
                client.meta.events.register(
                    "provide-client-params.ssm.GetParameter", lambda params, **_: seen.append(params)
                )
            return client

    start(ANTHROPIC_ENV, client_factory=Spy())

    assert seen[0]["Name"] == KEY_PARAM
    assert seen[0]["WithDecryption"] is True


def test_the_fake_provider_does_not_read_ssm(monkeypatch: pytest.MonkeyPatch) -> None:
    factory = CountingFactory()
    install(monkeypatch, FAKE_ENV, factory)

    response = entrypoint.handler(BAD_REQUEST, None)

    assert response["error"]["code"] == "bad_input"
    assert "ssm" not in factory.services


def test_the_fake_provider_starts_without_a_media_bucket(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    factory = CountingFactory()
    install(monkeypatch, {"LLM_PROVIDER": "fake"}, factory)

    bad = entrypoint.handler(BAD_REQUEST, None)
    beat = entrypoint.handler(check_beat_request(), None)

    assert bad["error"]["code"] == "bad_input"
    assert beat["error"]["code"] == "internal_error"
    assert API_KEY not in json.dumps(beat) and "frames/" not in json.dumps(beat)
    assert factory.services == []  # no s3 and no ssm client
    assert "startup_failed" not in caplog.text


def test_the_boto_loggers_stay_at_warning_even_at_debug_level(
    aws: Any, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    caplog.set_level(logging.DEBUG)
    install(monkeypatch, ANTHROPIC_ENV, CountingFactory())

    entrypoint.handler(BAD_REQUEST, None)
    entrypoint.handler(check_beat_request(), None)

    assert API_KEY not in caplog.text
    for name in ("botocore", "boto3", "urllib3"):
        assert logging.getLogger(name).getEffectiveLevel() == logging.WARNING


def test_the_app_logger_logs_info_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    logging.getLogger("app").setLevel(logging.WARNING)  # what a Lambda root logger would give

    configure_logging()

    assert logging.getLogger("app").getEffectiveLevel() == logging.INFO
    assert logging.getLogger("app.entrypoint").isEnabledFor(logging.INFO)


def test_the_app_logger_follows_log_level(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "error")

    configure_logging()

    assert logging.getLogger("app").getEffectiveLevel() == logging.ERROR
    monkeypatch.delenv("LOG_LEVEL")
    configure_logging()


@pytest.mark.parametrize(
    ("change", "log_fragment"),
    [
        ({"LLM_PROVIDER": None}, "LLM_PROVIDER is not set"),
        ({"MEDIA_BUCKET": None}, "MEDIA_BUCKET is not set"),
        ({"ANTHROPIC_KEY_PARAM": None}, "ANTHROPIC_KEY_PARAM is not set"),
        ({"ANTHROPIC_KEY_PARAM": "/thatkhong/dev/missing"}, "ParameterNotFound"),
        ({"HIGH_VALUE_ORDER_VND": "a lot"}, "ChallengeError"),
        ({"LLM_FAST_MODEL": None}, "invalid LLM configuration"),
        ({"LLM_PROVIDER": "openai_compat"}, "invalid LLM configuration"),
    ],
)
def test_a_start_up_failure_makes_every_request_internal_error_and_logs_no_secret(
    aws: Any,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    change: dict[str, str | None],
    log_fragment: str,
) -> None:
    caplog.set_level(logging.INFO)
    env = {key: value for key, value in (ANTHROPIC_ENV | change).items() if value is not None}
    install(monkeypatch, env, CountingFactory())

    responses = [entrypoint.handler(BAD_REQUEST, None), entrypoint.handler(classify_request(), None)]

    for response in responses:
        assert response["error"]["code"] == "internal_error"
        assert response["error"]["llm_usage"] == []
    assert log_fragment in caplog.text
    assert API_KEY not in caplog.text
    assert sum("startup_failed" in record.getMessage() for record in caplog.records) == 2  # one per attempt


def test_the_next_request_after_a_failed_start_tries_again(aws: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    env = dict(ANTHROPIC_ENV) | {"ANTHROPIC_KEY_PARAM": "/thatkhong/dev/not-yet"}
    factory = CountingFactory()
    install(monkeypatch, env, factory)

    assert entrypoint.handler(BAD_REQUEST, None)["error"]["code"] == "internal_error"
    boto3.client("ssm", region_name=REGION).put_parameter(
        Name=env["ANTHROPIC_KEY_PARAM"], Value=API_KEY, Type="SecureString"
    )
    assert entrypoint.handler(BAD_REQUEST, None)["error"]["code"] == "bad_input"
    assert entrypoint.handler(BAD_REQUEST, None)["error"]["code"] == "bad_input"
    assert factory.ssm_reads == 2  # the failed read and the good one, nothing after


def test_the_environment_is_read_only_through_start() -> None:
    """``handle`` itself reads no variable: the module has no ``os.environ`` access outside the runtime factory."""
    import inspect

    source = inspect.getsource(entrypoint.handle) + inspect.getsource(entrypoint._dispatch)
    assert "environ" not in source and "getenv" not in source
