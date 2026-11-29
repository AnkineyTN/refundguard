"""The real SDK, driven through ``httpx2.MockTransport``, must leak nothing about a request and must take nothing
about a request from the environment.

Two hazards, both of the SDK itself and not of the adapter's own code:

* its DEBUG logs hold the whole request body (system prompt, complaint, base64 images). ``ANTHROPIC_LOG=debug``,
  or a DEBUG root logger, switches them on;
* ``ANTHROPIC_CUSTOM_HEADERS`` is merged into the headers of every request after the authentication headers.

Each hazard has a control test that shows it is real when the protection is taken away, so the protection tests
cannot pass for lack of anything to catch.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import textwrap
from collections.abc import Callable, Iterable, Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path

import httpx2
import pytest

from app.llm import anthropic_client
from app.llm.anthropic_client import (
    FILTERED_SDK_LOGGERS,
    SDK_LOG_FILTER,
    AnthropicClient,
    silence_sdk_debug_logs,
)
from app.llm.errors import LLMBadRequestError, LLMConfigError, LLMError, LLMTimeoutError, LLMUnavailableError
from app.llm.factory import build_llm_runner
from app.llm.types import ImageInput, LLMCall
from app.schemas.generated import AiErrorCode, LlmTask, LlmTier
from tests.llm.fake_sdk import with_mock_transport
from tests.llm.helpers import HAIKU, SONNET, Answer, build_runner

SERVICE_ROOT = Path(__file__).resolve().parents[2]  # services/ai
SYSTEM_CANARY = "SYSTEM-PROMPT-CANARY-5521"
COMPLAINT_CANARY = "COMPLAINT-CANARY-5521 phone 0912345678"
IMAGE_CANARY = "SECRETIMAGEBASE64CANARY5521"
CANARIES = (SYSTEM_CANARY, COMPLAINT_CANARY, "0912345678", IMAGE_CANARY)

HEADERS_VARIABLE = "ANTHROPIC_CUSTOM_HEADERS"
AMBIENT_HEADERS = (
    "x-api-key: AMBIENT-KEY-6643\n"
    "authorization: Bearer AMBIENT-TOKEN-6643\n"
    "anthropic-beta: ambient-beta-6643\n"
    "x-ambient: AMBIENT-EXTRA-6643"
)


def canary_call(tier: LlmTier = LlmTier.fast) -> LLMCall:
    return LLMCall(
        task=LlmTask.check_beat if tier is LlmTier.fast else LlmTask.assess,
        tier=tier,
        model=HAIKU if tier is LlmTier.fast else SONNET,
        system=SYSTEM_CANARY,
        user_text=COMPLAINT_CANARY,
        images=(ImageInput(data_b64=IMAGE_CANARY),),
        json_schema={"type": "object", "properties": {}},
        max_output_tokens=100,
        timeout_s=5.0,
    )


def adapter_over(
    handler: Callable[[httpx2.Request], httpx2.Response] | None = None, **options: str
) -> tuple[AnthropicClient, list[httpx2.Request]]:
    """The adapter on a real SDK client built by its own constructor, with the HTTP layer mocked."""
    sdk, seen = with_mock_transport(AnthropicClient("dummy-key-test").sdk, handler)
    return AnthropicClient(client=sdk, **options), seen  # type: ignore[arg-type]


def raising(error: Exception) -> Callable[[httpx2.Request], httpx2.Response]:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise error

    return handler


def logged_text(records: Iterable[logging.LogRecord]) -> str:
    """Every record as a handler would print it, tracebacks included."""
    formatter = logging.Formatter()
    return "\n".join(formatter.format(record) for record in records)


@contextmanager
def everything_at_debug(caplog: pytest.LogCaptureFixture) -> Iterator[None]:
    with ExitStack() as stack:
        stack.enter_context(caplog.at_level(logging.DEBUG))
        for name in ("anthropic", "httpx2", "httpcore2", "httpx", "httpcore"):
            stack.enter_context(caplog.at_level(logging.DEBUG, logger=name))
        yield


@contextmanager
def without_the_filter() -> Iterator[None]:
    loggers = [logging.getLogger(name) for name in FILTERED_SDK_LOGGERS]
    for sdk_logger in loggers:
        sdk_logger.removeFilter(SDK_LOG_FILTER)
    try:
        yield
    finally:
        for sdk_logger in loggers:
            sdk_logger.addFilter(SDK_LOG_FILTER)


def run_the_scenarios() -> None:
    """Calls that carry the canaries: an answer, an API error, two transport failures, and the beta route."""
    call = canary_call(LlmTier.fast)
    adapter_over()[0].complete_json(call)
    error_body = {"type": "error", "error": {"type": "invalid_request_error", "message": "api says no"}}
    with pytest.raises(LLMBadRequestError):
        adapter_over(lambda request: httpx2.Response(400, json=error_body))[0].complete_json(call)
    with pytest.raises(LLMTimeoutError):
        adapter_over(raising(httpx2.ReadTimeout("slow")))[0].complete_json(call)
    with pytest.raises(LLMUnavailableError):
        adapter_over(raising(httpx2.ConnectError("down")))[0].complete_json(call)
    adapter_over(strong_fallbacks="default")[0].complete_json(canary_call(LlmTier.strong))


# --------------------------------------------------------------------------- hazard 1: the SDK's own DEBUG logs


def test_the_filter_sits_once_on_every_sdk_logger_found_at_import() -> None:
    assert {"anthropic._base_client", "anthropic._response", "anthropic._tracing"} <= set(FILTERED_SDK_LOGGERS)
    silence_sdk_debug_logs()  # calling it again must not stack a second filter
    for name in FILTERED_SDK_LOGGERS:
        assert logging.getLogger(name).filters.count(SDK_LOG_FILTER) == 1, name


def test_debug_logging_of_the_sdk_never_carries_request_content(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_LOG", "debug")  # read when the SDK is imported; the fresh-process test below uses it
    with everything_at_debug(caplog):
        run_the_scenarios()
    text = logged_text(caplog.records)
    for marker in CANARIES:
        assert marker not in text, f"{marker!r} reached a log record"
    # logging was really on: the HTTP library still logs the line of each request, and no SDK DEBUG record survives
    assert 'HTTP Request: POST https://api.anthropic.com/v1/messages "HTTP/1.1 200 OK"' in text
    assert [r.getMessage() for r in caplog.records if r.name.startswith("anthropic") and r.levelno < logging.INFO] == []


def test_the_filter_only_drops_debug_records_so_warnings_still_show(caplog: pytest.LogCaptureFixture) -> None:
    sdk_logger = logging.getLogger("anthropic._base_client")
    with everything_at_debug(caplog):
        sdk_logger.debug("a debug line")
        sdk_logger.info("an info line")
        sdk_logger.warning("a warning line")
    assert [r.getMessage() for r in caplog.records if r.name == sdk_logger.name] == ["an info line", "a warning line"]


def test_control_without_the_filter_the_sdk_does_log_the_whole_request(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If this fails the SDK stopped logging request bodies: the filter may be unnecessary, so revisit it."""
    monkeypatch.setenv("ANTHROPIC_LOG", "debug")
    # AnthropicClient() puts the filter back on every SDK logger; keep it off for this control.
    monkeypatch.setattr(anthropic_client, "silence_sdk_debug_logs", lambda: ())
    with without_the_filter(), everything_at_debug(caplog):
        adapter_over()[0].complete_json(canary_call())
    text = logged_text(caplog.records)
    for marker in (SYSTEM_CANARY, COMPLAINT_CANARY, IMAGE_CANARY):
        assert marker in text


CHILD_PROGRAM = textwrap.dedent(
    """
    import logging, sys
    from app.llm.anthropic_client import AnthropicClient   # imports the SDK, then filters its loggers
    import httpx2
    from app.llm.types import ImageInput, LLMCall
    from app.schemas.generated import LlmTask, LlmTier

    if sys.argv[1] == "root-debug":
        logging.basicConfig(level=logging.DEBUG)       # an application that logs at DEBUG
    body = {"id": "m", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
            "content": [{"type": "text", "text": "{}"}], "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1}}
    built_like_the_factory = AnthropicClient("dummy-key-test").sdk
    sdk = built_like_the_factory.copy(                      # same key, URL and options; the HTTP layer is a mock
        http_client=httpx2.Client(transport=httpx2.MockTransport(lambda request: httpx2.Response(200, json=body))),
    )
    call = LLMCall(task=LlmTask.check_beat, tier=LlmTier.fast, model="claude-haiku-5-5",
                   system="SYSTEM-PROMPT-CANARY-5521", user_text="COMPLAINT-CANARY-5521 phone 0912345678",
                   images=(ImageInput(data_b64="SECRETIMAGEBASE64CANARY5521"),),
                   json_schema={"type": "object"}, max_output_tokens=10, timeout_s=5.0)
    print(AnthropicClient(client=sdk).complete_json(call).text)
    """
)


@pytest.mark.parametrize(
    ("how_debug_is_switched_on", "extra_environment"),
    [("ANTHROPIC_LOG=debug", {"ANTHROPIC_LOG": "debug"}), ("root-debug", {})],
)
def test_a_fresh_process_with_debug_logging_on_leaks_nothing(
    how_debug_is_switched_on: str, extra_environment: dict[str, str]
) -> None:
    done = subprocess.run(
        [sys.executable, "-c", CHILD_PROGRAM, how_debug_is_switched_on],
        cwd=SERVICE_ROOT,
        env={**os.environ, **extra_environment},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "{}"
    output = done.stdout + done.stderr
    for marker in CANARIES:
        assert marker not in output, f"{marker!r} reached the process output"
    assert "HTTP Request: POST https://api.anthropic.com/v1/messages" in done.stderr, "debug logging was not on"


# --------------------------------------------------------------------------- hazard 2: ANTHROPIC_CUSTOM_HEADERS


def test_a_custom_headers_variable_is_refused_by_name_and_never_echoed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(HEADERS_VARIABLE, AMBIENT_HEADERS)
    with pytest.raises(LLMConfigError) as info:
        AnthropicClient("dummy-key-test")
    assert info.value.code is AiErrorCode.llm_config
    assert HEADERS_VARIABLE in str(info.value)
    assert "AMBIENT" not in str(info.value)


@pytest.mark.parametrize("blank", ["", "   ", "\n"])
def test_a_blank_custom_headers_variable_changes_nothing_so_it_is_accepted(
    monkeypatch: pytest.MonkeyPatch, blank: str
) -> None:
    monkeypatch.setenv(HEADERS_VARIABLE, blank)
    adapter, seen = adapter_over()
    adapter.complete_json(canary_call())
    assert seen[0].headers["x-api-key"] == "dummy-key-test"


def test_the_variable_is_checked_again_on_every_call_and_no_request_is_made(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter, seen = adapter_over()
    monkeypatch.setenv(HEADERS_VARIABLE, AMBIENT_HEADERS)  # set after the client was built
    runner, sleeper = build_runner(adapter)
    with pytest.raises(LLMError) as info:
        runner.run(task=LlmTask.check_beat, output_model=Answer, system="s", user_text="u")
    assert isinstance(info.value, LLMConfigError)
    assert HEADERS_VARIABLE in str(info.value)
    assert seen == [], "a request was sent although the environment could rewrite its headers"
    assert sleeper.sleeps == []  # a configuration error is not retried
    assert [u.error_code for u in info.value.usages] == [AiErrorCode.llm_config]


def test_the_factory_refuses_the_anthropic_provider_but_the_fake_one_has_no_sdk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(HEADERS_VARIABLE, AMBIENT_HEADERS)
    anthropic_env = {
        "LLM_PROVIDER": "anthropic",
        "LLM_FAST_MODEL": HAIKU,
        "LLM_STRONG_MODEL": SONNET,
        "TK_ANTHROPIC_API_KEY": "dummy-key-test",
    }
    with pytest.raises(LLMConfigError, match=HEADERS_VARIABLE):
        build_llm_runner(anthropic_env)
    build_llm_runner({"LLM_PROVIDER": "fake"})


def test_control_without_the_guard_the_variable_replaces_the_key_on_the_wire(monkeypatch: pytest.MonkeyPatch) -> None:
    """If this fails the SDK no longer lets the variable override its headers: the guard may be unnecessary."""
    monkeypatch.setattr(anthropic_client, "REFUSED_ENVIRONMENT_VARIABLES", ())
    monkeypatch.setenv(HEADERS_VARIABLE, AMBIENT_HEADERS)
    adapter, seen = adapter_over()
    adapter.complete_json(canary_call())
    (request,) = seen
    assert request.headers["x-api-key"] == "AMBIENT-KEY-6643"
    assert request.headers["authorization"] == "Bearer AMBIENT-TOKEN-6643"
    assert request.headers["anthropic-beta"] == "ambient-beta-6643"


def test_loggers_registered_after_import_are_filtered_when_a_client_is_built() -> None:
    """An SDK module imported later (for example anthropic.lib.tools._memories) only creates its logger then."""
    from tests.llm.fake_sdk import FakeSDK

    late = logging.getLogger("anthropic.lib.late_import_probe")
    late.removeFilter(anthropic_client.SDK_LOG_FILTER)
    try:
        assert anthropic_client.SDK_LOG_FILTER not in late.filters
        anthropic_client.AnthropicClient(client=FakeSDK(outcomes=[]))  # type: ignore[arg-type]
        assert anthropic_client.SDK_LOG_FILTER in late.filters
    finally:
        late.removeFilter(anthropic_client.SDK_LOG_FILTER)
