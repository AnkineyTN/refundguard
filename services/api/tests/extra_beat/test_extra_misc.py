"""The rest of A7a3: the switch (off keeps everything as it was), cost and rate limits, row sizes, config and infra."""

from __future__ import annotations

import json
import re
from collections import deque
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]

from app import clock, db, rate_limit
from app.ai_client import EXTRA_BEAT, FakeAiClient
from app.buyer_requests import estimate_micros
from app.config import ENV_VARS, ConfigError, Settings
from app.pipeline_trigger import LambdaPipelineTrigger, RecordingPipelineTrigger
from app.schemas.generated import BeatCheckOutcome
from tests.capture.helpers import make_shop, many_lines, play, play_all, start
from tests.contract_schema import REPO_ROOT
from tests.events import error_code, json_body
from tests.extra_beat.helpers import (
    NEED,
    detail,
    get_session,
    next_beat,
    request_row,
    run_pipeline,
    session_row,
    to_awaiting,
)
from tests.pipeline.helpers import pipeline_event, steer

pytestmark = pytest.mark.usefixtures("_moto")

MAX_ROW_BYTES = 400 * 1024  # the limit of one DynamoDB item


def _bytes(row: dict[str, Any]) -> int:
    return len(json.dumps(row, ensure_ascii=False).encode("utf-8"))


# ------------------------------------------------------------------------------------------ switch off


def test_extra_beat_switch_off_keeps_the_flow_as_it_was(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, trigger: RecordingPipelineTrigger
) -> None:
    monkeypatch.setenv("EXTRA_BEAT_ENABLED", "false")
    started = start(make_shop(("Coc su",)))
    play_all(started)
    assert session_row(started)["status"] == "complete"  # `open` -> `complete`, never `assessing`
    assert trigger.invocations == [pipeline_event(started)]
    body = json_body(get_session(started))
    assert body["status"] == "complete"
    assert not {"extra_expires_at", "extra_items", "server_now"} & set(body)  # the three new fields are not sent

    steer(fake_ai, monkeypatch, labels={"i1": NEED})  # the line needs evidence, but nobody asks for it
    assert run_pipeline(started) == "ready"
    row = request_row(started)
    assert row["status"] == "ready" and row["label"] == "need_more_evidence"
    assert "extra" not in row["items"][0] and "extra_deadline_at" not in row
    assert session_row(started)["status"] == "complete" and "extra" not in session_row(started)
    assert fake_ai.calls[EXTRA_BEAT] == 0
    answer = next_beat(started)
    assert answer["statusCode"] == 409 and error_code(answer) == "session_complete"
    seen = detail(started)
    assert seen["status"] == "ready" and "extra_deadline_at" not in seen and "extra_beat" not in seen["items"][0]


def test_extra_beat_switch_off_still_ends_a_phase_that_began_while_it_was_on(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    monkeypatch.setenv("EXTRA_BEAT_ENABLED", "false")
    assert json_body(play(aw.started))["next"] == "done"  # the buyer may still finish what was asked
    assert request_row(aw.started)["status"] == "assessing"
    assert run_pipeline(aw.started, reassess=["i1"]) == "ready"


# ------------------------------------------------------------------------------------- cost and limits


def test_extra_beat_estimate_formula() -> None:
    # n = 1: B = 3 beats; n = 4: B = 6 beats. check_beat 500, assess (strong) 25000.
    assert estimate_micros(1, 25_000, 500) == 2 * 3 * 500 + 1 * 25_000
    assert estimate_micros(1, 25_000, 500, extra_beat=True) == 2 * (3 + 1) * 500 + 2 * 1 * 25_000
    assert estimate_micros(4, 1_500, 500) == 2 * 6 * 500 + 4 * 1_500
    assert estimate_micros(4, 1_500, 500, extra_beat=True) == 2 * (6 + 4) * 500 + 2 * 4 * 1_500


@pytest.mark.parametrize(("switch", "expected"), [("true", 54_000), ("false", 28_000)])
def test_extra_beat_estimate_is_stored_with_the_formula_of_the_switch(
    switch: str, expected: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("EXTRA_BEAT_ENABLED", switch)
    started = start(make_shop(("Coc su",)))
    row = request_row(started)
    assert row["assess_tier"] == "strong" and row["cost_estimate_micros"] == expected


def test_extra_beat_does_not_count_another_session_for_the_shop(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    shop_id = started.shop.shop_id
    assert rate_limit.used(rate_limit.SESSIONS, shop_id, clock.epoch_s()) == 1  # the one session of the request
    assert json_body(play(started))["next"] == "done"
    assert run_pipeline(started, reassess=["i1"]) == "ready"
    assert rate_limit.used(rate_limit.SESSIONS, shop_id, clock.epoch_s()) == 1  # still one
    assert db.get_item("capture_sessions", {"request_id": started.request_id}) is not None


def test_extra_beat_costs_go_to_the_request_and_the_day(monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    before = request_row(started)["llm_cost_micros"]
    assert json_body(play(started))["next"] == "done"
    after_beat = request_row(started)["llm_cost_micros"]
    assert after_beat == before + fake_ai.cost_micros["check_beat"]  # the check of the extra beat
    assert run_pipeline(started, reassess=["i1"]) == "ready"
    assert request_row(started)["llm_cost_micros"] == after_beat + fake_ai.cost_micros["assess"]


# ----------------------------------------------------------------------------------------------- sizes


def test_extra_beat_rows_of_ten_lines_and_24_beats_stay_under_the_dynamodb_limit(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    started = start(make_shop(many_lines(10)))
    # Every one of the 24 beats is tried twice (first a fail, then a pass): frames, check and capture meta twice.
    fake_ai.beat_outcomes = deque([BeatCheckOutcome.fail, BeatCheckOutcome.pass_] * 24)
    play_all(started)
    labels = {f"i{number}": NEED for number in range(1, 11)}
    steer(fake_ai, monkeypatch, labels=labels)
    assert run_pipeline(started) == "awaiting_extra"
    assert len(session_row(started)["beats"]) == 24
    while json_body(play(started))["next"] != "done":
        pass
    assert run_pipeline(started, reassess=[f"i{number}" for number in range(1, 11)]) == "ready"

    session, row = session_row(started), request_row(started)
    assert len(session["beats"]) == 24 and len(row["capture"]) == 24
    assert all(len(beat["attempts"]) == 2 for beat in session["beats"])
    attempt = session["beats"][-1]["attempts"][0]
    assert attempt["frame_keys"] and attempt["check"] and attempt["capture_meta"]
    assert _bytes(row) < MAX_ROW_BYTES
    assert _bytes(session) < MAX_ROW_BYTES


# ----------------------------------------------------------------------------------- config and infra


def test_extra_beat_config_reads_the_switch() -> None:
    assert Settings.from_env({}).extra_beat_enabled is False  # off by default
    assert Settings.from_env({"EXTRA_BEAT_ENABLED": ""}).extra_beat_enabled is False
    assert Settings.from_env({"EXTRA_BEAT_ENABLED": "false"}).extra_beat_enabled is False
    assert Settings.from_env({"EXTRA_BEAT_ENABLED": "true"}).extra_beat_enabled is True
    assert Settings.from_env({"EXTRA_BEAT_ENABLED": " TRUE "}).extra_beat_enabled is True
    assert "EXTRA_BEAT_ENABLED" in ENV_VARS
    assert "EXTRA_BEAT_WINDOW_S" not in ENV_VARS  # a constant of the code
    for bad in ("yes", "1", "on"):
        with pytest.raises(ConfigError, match="EXTRA_BEAT_ENABLED") as caught:
            Settings.from_env({"EXTRA_BEAT_ENABLED": bad})
        assert "EXTRA_BEAT_ENABLED" in str(caught.value) and bad not in str(caught.value)  # the value is not echoed


def test_extra_beat_window_is_ten_minutes_in_code() -> None:
    from app import extra_beat

    assert extra_beat.EXTRA_BEAT_WINDOW_S == 600


def test_extra_beat_infra_md_lists_the_switch_apart_from_the_common_variables() -> None:
    text = (REPO_ROOT / "docs" / "contracts" / "infra.md").read_text(encoding="utf-8")
    line = next(line for line in text.splitlines() if "`EXTRA_BEAT_ENABLED`" in line and "ExtraBeatEnabled" in line)
    assert "`EXTRA_BEAT_WINDOW_S` (600)" in line and "hằng số trong code" in line
    common = next(line for line in text.splitlines() if line.startswith("- `ApiFunction`, `PipelineFunction`:"))
    assert "EXTRA_BEAT" not in common  # the line the config test compares with the other variables
    assert "`ExtraBeatEnabled`" in text and "`extra_beat_enabled`" in text


def _template() -> dict[str, Any]:
    class Loader(yaml.SafeLoader):  # type: ignore[misc]
        pass

    def tag(loader: yaml.SafeLoader, suffix: str, node: yaml.Node) -> Any:
        if isinstance(node, yaml.ScalarNode):
            return {suffix: loader.construct_scalar(node)}
        if isinstance(node, yaml.SequenceNode):
            return {suffix: loader.construct_sequence(node, deep=True)}
        assert isinstance(node, yaml.MappingNode)
        return {suffix: loader.construct_mapping(node, deep=True)}

    Loader.add_multi_constructor("!", tag)
    loaded = yaml.load((REPO_ROOT / "infra" / "template.yaml").read_text(encoding="utf-8"), Loader=Loader)
    assert isinstance(loaded, dict)
    return loaded


def test_extra_beat_template_has_the_parameter_and_gives_it_to_both_functions() -> None:
    template = _template()
    parameter = template["Parameters"]["ExtraBeatEnabled"]
    assert parameter["Type"] == "String" and parameter["Default"] == "true"  # on since the web app supports it (A7a4)
    assert parameter["AllowedValues"] == ["true", "false"]
    for name in ("ApiFunction", "PipelineFunction"):
        variables = template["Resources"][name]["Properties"]["Environment"]["Variables"]
        assert variables["EXTRA_BEAT_ENABLED"] == {"Ref": "ExtraBeatEnabled"}
    # The window is a constant of the code: no variable and no parameter for it.
    assert "EXTRA_BEAT_WINDOW_S" not in json.dumps(template)


def test_extra_beat_deploy_workflow_passes_the_input_to_the_template_parameter() -> None:
    workflow = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8"))
    triggers = workflow.get("on", workflow.get(True))
    given = triggers["workflow_dispatch"]["inputs"]["extra_beat_enabled"]
    assert given["type"] == "boolean" and given["default"] is True  # on since A7a4
    steps = {step.get("name"): step for step in workflow["jobs"]["deploy"]["steps"]}
    deploy = steps["Deploy"]
    assert deploy["env"]["EXTRA_BEAT_ENABLED"] == "${{ inputs.extra_beat_enabled }}"
    assert '"ExtraBeatEnabled=$EXTRA_BEAT_ENABLED"' in deploy["run"]  # always passed, so every deploy sets it
    summary = steps["Summary"]
    assert summary["env"]["EXTRA_BEAT_ENABLED"] == "${{ inputs.extra_beat_enabled }}"
    assert re.search(r"Extra beat enabled: \$\{EXTRA_BEAT_ENABLED\}", summary["run"])


def test_extra_beat_infra_readme_lists_the_parameter() -> None:
    text = (REPO_ROOT / "infra" / "README.md").read_text(encoding="utf-8")
    assert "| `ExtraBeatEnabled` | `true` | `EXTRA_BEAT_ENABLED`" in text and "`extra_beat_enabled`" in text


# ------------------------------------------------------------------------------------ the trigger payload


class _RecordingLambda:
    def __init__(self) -> None:
        self.payloads: list[dict[str, Any]] = []

    def invoke(self, **kwargs: Any) -> None:
        assert kwargs["InvocationType"] == "Event"
        self.payloads.append(json.loads(kwargs["Payload"]))


def test_extra_beat_trigger_payload_has_the_lines_only_when_there_are_some() -> None:
    client = _RecordingLambda()
    trigger = LambdaPipelineTrigger("tk-test-pipeline", client)
    trigger.start("k7m4q2xa", "01KB2Y3J6Q8W4N5T7V9XAC0DEF")
    trigger.start("k7m4q2xa", "01KB2Y3J6Q8W4N5T7V9XAC0DEF", ["i1", "i3"])
    trigger.start("k7m4q2xa", "01KB2Y3J6Q8W4N5T7V9XAC0DEF", [])
    assert client.payloads == [
        {"shop_id": "k7m4q2xa", "request_id": "01KB2Y3J6Q8W4N5T7V9XAC0DEF"},
        {"shop_id": "k7m4q2xa", "request_id": "01KB2Y3J6Q8W4N5T7V9XAC0DEF", "reassess_item_ids": ["i1", "i3"]},
        {"shop_id": "k7m4q2xa", "request_id": "01KB2Y3J6Q8W4N5T7V9XAC0DEF"},
    ]
    recording = RecordingPipelineTrigger()
    recording.start("k7m4q2xa", "01KB2Y3J6Q8W4N5T7V9XAC0DEF", ["i2"])
    assert recording.invocations[0]["reassess_item_ids"] == ["i2"]
