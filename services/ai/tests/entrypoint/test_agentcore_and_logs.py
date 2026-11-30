"""The AgentCore app (over a fake ``bedrock_agentcore`` module) and the one log line of each request."""

from __future__ import annotations

import importlib
import logging
import re
import sys
import types
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from app import entrypoint
from app.runtime import AiRuntime, LazyRuntime
from tests.entrypoint.helpers import (
    assess_request,
    assess_runner,
    check_beat_request,
    check_beat_runner,
    classify_request,
    classify_runner,
    frames,
    timeout_runner,
)


class FakeAgentCoreApp:
    """Records the function registered with ``@app.entrypoint``; ``run`` must never be called by a test."""

    def __init__(self) -> None:
        self.registered: Callable[..., Any] | None = None
        self.ran = False

    def entrypoint(self, function: Callable[..., Any]) -> Callable[..., Any]:
        self.registered = function
        return function

    def run(self) -> None:
        self.ran = True


@pytest.fixture
def agentcore_app(monkeypatch: pytest.MonkeyPatch) -> Iterator[types.ModuleType]:
    package = types.ModuleType("bedrock_agentcore")
    runtime = types.ModuleType("bedrock_agentcore.runtime")
    runtime.BedrockAgentCoreApp = FakeAgentCoreApp  # type: ignore[attr-defined]
    package.runtime = runtime  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "bedrock_agentcore", package)
    monkeypatch.setitem(sys.modules, "bedrock_agentcore.runtime", runtime)
    monkeypatch.delitem(sys.modules, "app.agentcore_app", raising=False)
    module = importlib.import_module("app.agentcore_app")
    yield module
    sys.modules.pop("app.agentcore_app", None)


def install_runtime(monkeypatch: pytest.MonkeyPatch, runner: Any) -> None:
    runtime = AiRuntime(runner=runner, frames=frames())  # type: ignore[arg-type]
    monkeypatch.setattr(entrypoint, "RUNTIME", LazyRuntime(lambda: runtime))


def test_the_function_is_registered_and_the_server_is_not_started(agentcore_app: types.ModuleType) -> None:
    assert isinstance(agentcore_app.app, FakeAgentCoreApp)
    assert agentcore_app.app.registered is agentcore_app.invoke
    assert agentcore_app.app.ran is False


def test_the_payload_goes_to_handle_with_the_runner_and_the_reader(
    agentcore_app: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = classify_runner()
    install_runtime(monkeypatch, runner)
    seen: dict[str, Any] = {}

    def spy(payload: Any, *, runner: Any, frames: Any) -> dict[str, Any]:
        seen.update(payload=payload, runner=runner, frames=frames)
        return {"answer": 42}

    monkeypatch.setattr(entrypoint, "handle", spy)
    payload = classify_request()

    assert agentcore_app.invoke(payload) == {"answer": 42}
    assert seen["payload"] is payload
    assert seen["runner"] is runner
    assert seen["frames"] is entrypoint.RUNTIME.get().frames  # type: ignore[union-attr]


def test_agentcore_gives_the_same_result_as_the_lambda_handler(
    agentcore_app: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_runtime(monkeypatch, check_beat_runner())
    via_agentcore = agentcore_app.invoke(check_beat_request())
    install_runtime(monkeypatch, check_beat_runner())
    via_lambda = entrypoint.handler(check_beat_request(), None)

    def without_latency(result: dict[str, Any]) -> dict[str, Any]:
        return result | {"llm_usage": [{**row, "latency_ms": 0} for row in result["llm_usage"]]}

    assert without_latency(via_agentcore) == without_latency(via_lambda)


def test_agentcore_answers_a_bad_payload_with_an_error_response(
    agentcore_app: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_runtime(monkeypatch, classify_runner())

    assert agentcore_app.invoke("not an object")["error"]["code"] == "bad_input"


def test_only_agentcore_app_imports_bedrock_agentcore() -> None:
    from pathlib import Path

    app_dir = Path(entrypoint.__file__).parent
    importers = [
        path.relative_to(app_dir).as_posix()
        for path in app_dir.rglob("*.py")
        if "bedrock_agentcore" in path.read_text(encoding="utf-8").replace("`bedrock_agentcore`", "")
        and re.search(r"^\s*(from|import)\s+bedrock_agentcore", path.read_text(encoding="utf-8"), re.MULTILINE)
    ]
    assert importers == ["agentcore_app.py"]


# ---- the log line of a request ----------------------------------------------------------------------------------

LINE = re.compile(
    r"ai_request mode=(?P<mode>\S+) outcome=(?P<outcome>\S+) latency_ms=(?P<latency>\d+) "
    r"llm_calls=(?P<calls>\d+) cost_usd_micros=(?P<cost>\d+)$"
)
PERSONAL = ["gốm", "men lam", "Bình", "frames/", "references/", "k7m4q2xa", "472", "01KB2Y3J6Q8W4N5T7V9XAC0DEF"]


def request_lines(caplog: pytest.LogCaptureFixture) -> list[re.Match[str]]:
    matches = [LINE.match(record.getMessage()) for record in caplog.records if "ai_request" in record.getMessage()]
    return [match for match in matches if match is not None]


@pytest.mark.parametrize(
    ("make_request", "make_runner", "mode", "outcome", "calls"),
    [
        (classify_request, classify_runner, "classify", "ok", 1),
        (check_beat_request, check_beat_runner, "check_beat", "ok", 1),
        (assess_request, assess_runner, "assess", "ok", 1),
        (check_beat_request, timeout_runner, "check_beat", "llm_timeout", 3),
        (assess_request, timeout_runner, "assess", "llm_timeout", 3),
        (classify_request, timeout_runner, "classify", "ok", 3),  # a fallback is still a result
    ],
)
def test_each_request_logs_one_line_with_mode_outcome_latency_calls_and_cost(
    caplog: pytest.LogCaptureFixture,
    make_request: Callable[[], dict[str, Any]],
    make_runner: Callable[[], Any],
    mode: str,
    outcome: str,
    calls: int,
) -> None:
    caplog.set_level(logging.DEBUG)

    response = entrypoint.handle(make_request(), runner=make_runner(), frames=frames())

    lines = request_lines(caplog)
    assert len(lines) == 1
    assert lines[0]["mode"] == mode
    assert lines[0]["outcome"] == outcome
    assert int(lines[0]["calls"]) == calls
    assert lines[0]["latency"].isdigit()
    usages = response["error"]["llm_usage"] if "error" in response else _usages_of(response)
    assert int(lines[0]["cost"]) == sum(row["cost_usd_micros"] for row in usages)
    for fragment in PERSONAL:
        assert fragment not in caplog.text


def _usages_of(response: dict[str, Any]) -> list[dict[str, Any]]:
    if "classification" in response:
        return list(response["classification"]["llm_usage"])
    return list(response["llm_usage"])


def test_the_cost_in_the_log_is_the_sum_of_the_usage_rows(caplog: pytest.LogCaptureFixture) -> None:
    from app.llm.config import LLMSettings
    from app.llm.fake import FakeJSON, FakeLLMClient
    from app.llm.pricing import PriceTable
    from app.llm.runner import LLMRunner
    from tests.check_beat.helpers import passing

    caplog.set_level(logging.INFO)
    client = FakeLLMClient(
        script={"check_beat": [FakeJSON(passing("closeup"), input_tokens=100_000, output_tokens=2_000)]}
    )
    runner = LLMRunner(
        client,
        LLMSettings(fast_model="claude-haiku-5-5", strong_model="claude-sonnet-5-5"),
        PriceTable.default(),
        sleep=lambda _s: None,
    )

    response = entrypoint.handle(check_beat_request(), runner=runner, frames=frames())

    expected = sum(row["cost_usd_micros"] for row in response["llm_usage"])
    assert expected > 0
    assert int(request_lines(caplog)[0]["cost"]) == expected


@pytest.mark.parametrize("payload", [None, {"mode": "bogus"}, {"mode": "classify", "schema_version": "9"}])
def test_a_bad_request_is_logged_too(caplog: pytest.LogCaptureFixture, payload: Any) -> None:
    caplog.set_level(logging.INFO)

    entrypoint.handle(payload, runner=classify_runner(), frames=frames())

    lines = request_lines(caplog)
    assert len(lines) == 1
    assert lines[0]["outcome"] == "bad_input"
    assert lines[0]["calls"] == "0"


def test_a_request_with_a_failed_start_is_logged_as_internal_error(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    monkeypatch.setattr(entrypoint, "RUNTIME", LazyRuntime(lambda: (_ for _ in ()).throw(RuntimeError("down"))))

    entrypoint.handler(classify_request(), None)

    lines = request_lines(caplog)
    assert [(line["mode"], line["outcome"]) for line in lines] == [("classify", "internal_error")]
    assert "down" not in caplog.text
