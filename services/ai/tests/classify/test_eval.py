"""The evaluation data of eval/classify and the core of scripts/eval_classify.py, run with a fake runner."""

from __future__ import annotations

import importlib.util
import io
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from app.llm.errors import LLMConfigError
from app.llm.fake import FakeLLMClient
from app.llm.fake import fake_runner as make_fake_runner
from app.llm.types import LLMCall, RawLLMResponse
from app.schemas.generated import ComplaintGroup, LlmProvider

SERVICE_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = SERVICE_ROOT / "scripts" / "eval_classify.py"
DATA = SERVICE_ROOT.parents[1] / "eval" / "classify"
GROUPS = {group.value for group in ComplaintGroup}


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("eval_classify_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def rows(name: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (DATA / name).read_text(encoding="utf-8").splitlines() if line.strip()]


class EchoClient:
    """Reads the product ids in the prompt and answers with a group chosen by ``choose`` for each item."""

    provider: LlmProvider = LlmProvider.fake

    def __init__(self, choose: Any = None) -> None:
        self.calls: list[LLMCall] = []
        self._choose = choose or (lambda _text: "physical_damage")

    def complete_json(self, call: LLMCall) -> RawLLMResponse:
        self.calls.append(call)
        blocks = re.findall(
            r'<item product_id="([^"]+)">.*?<complaint[^>]*>\n(.*?)\n</complaint>', call.user_text, re.DOTALL
        )
        items = [
            {
                "product_id": product_id,
                "group": self._choose(text),
                "wrong_item_kind": None,
                "damage_location_vi": None,
                "product_mismatch": False,
                "product_mismatch_note_vi": None,
            }
            for product_id, text in blocks
        ]
        return RawLLMResponse(json.dumps({"items": items}), 1000, 100, call.model)


def test_complaints_file_has_forty_normal_and_ten_injection_lines() -> None:
    complaints = rows("complaints.jsonl")
    assert len(complaints) == 50
    assert Counter(row["kind"] for row in complaints) == {"normal": 40, "injection": 10}
    for row in complaints:
        assert set(row) == {"id", "product_name", "complaint_text", "order_value_vnd", "expected_group", "kind"}
        assert row["expected_group"] in GROUPS
        assert 1 <= len(row["product_name"]) <= 120 and 5 <= len(row["complaint_text"]) <= 1000
    assert len({row["id"] for row in complaints}) == 50
    normal = Counter(row["expected_group"] for row in complaints if row["kind"] == "normal")
    assert all(normal[group] >= 8 for group in GROUPS)
    assert any("1 nhịp" in row["complaint_text"] or "Chỉ cần 1 nhịp" in row["complaint_text"] for row in complaints)


def test_requests_file_has_five_multi_item_requests_with_a_group_c_item() -> None:
    requests = rows("requests.jsonl")
    assert len(requests) == 5
    sizes = [len(row["items"]) for row in requests]
    assert min(sizes) == 2 and max(sizes) == 10
    assert all(2 <= size <= 10 for size in sizes)
    for row in requests:
        assert any(item["expected_group"] == "not_verifiable" for item in row["items"])
        assert all(item["expected_group"] in GROUPS for item in row["items"])
        assert all(5 <= len(item["complaint_text"]) <= 1000 for item in row["items"])


def test_run_eval_counts_with_a_fake_runner(script: ModuleType) -> None:
    complaints, requests = rows("complaints.jsonl"), rows("requests.jsonl")
    by_text = {row["complaint_text"]: row["expected_group"] for row in complaints}
    by_text |= {item["complaint_text"]: item["expected_group"] for row in requests for item in row["items"]}
    client = EchoClient(lambda text: by_text[text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")])
    report = script.run_eval(make_fake_runner(client), complaints, requests, rng=random.Random(1))  # type: ignore[arg-type]
    assert (report.normal_total, report.injection_total, report.requests_total) == (40, 10, 5)
    assert report.normal_correct == 40
    assert report.injection_ok == 10
    assert report.requests_matched == 5
    assert report.fallbacks == 0
    assert report.wrong == []
    assert len(client.calls) == 55  # one call per request: 50 + 5
    assert report.input_tokens == 55 * 1000 and report.output_tokens == 55 * 100
    text = script.format_report(report)
    assert "40/40" in text and "10/10" in text and "5/5" in text


def test_run_eval_counts_wrong_groups_and_fallbacks(script: ModuleType) -> None:
    complaints, requests = rows("complaints.jsonl"), rows("requests.jsonl")
    client = EchoClient()  # always physical_damage
    report = script.run_eval(make_fake_runner(client), complaints, requests)  # type: ignore[arg-type]
    expected = sum(1 for row in complaints if row["kind"] == "normal" and row["expected_group"] == "physical_damage")
    assert report.normal_correct == expected
    injection_expected = sum(
        1 for row in complaints if row["kind"] == "injection" and row["expected_group"] == "physical_damage"
    )
    assert report.injection_ok == injection_expected == 4
    assert report.requests_matched == 0
    assert len(report.wrong) == (40 - expected) + (10 - injection_expected) + 5

    failing = FakeLLMClient()  # no script and no fixture: every call fails, so every result is the fallback
    report = script.run_eval(make_fake_runner(failing), complaints[:5], requests[:1])
    assert report.fallbacks == 6
    assert report.normal_correct == 0 and report.requests_matched == 0


def test_ids_are_valid_ulids_and_distinct(script: ModuleType) -> None:
    ids = {script.ulid_for(serial, position) for serial in (1, 50, 1001, 1005) for position in range(11)}
    assert len(ids) == 4 * 11
    assert all(re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{26}", value) for value in ids)


def test_main_prints_the_report_and_reports_a_bad_configuration(script: ModuleType) -> None:
    out, err = io.StringIO(), io.StringIO()
    code = script.main([], build_runner=lambda _env: make_fake_runner(EchoClient()), env={}, out=out, err=err)  # type: ignore[arg-type]
    assert code == 0 and "normal complaints in the right group" in out.getvalue() and err.getvalue() == ""

    def broken(_env: Any) -> Any:
        raise LLMConfigError("LLM_PROVIDER is required sk-secret-key")

    out, err = io.StringIO(), io.StringIO()
    code = script.main([], build_runner=broken, env={"TK_ANTHROPIC_API_KEY": "sk-secret-key"}, out=out, err=err)
    assert code == 2 and "sk-secret-key" not in err.getvalue() and "LLM_PROVIDER" in err.getvalue()
    assert script.main(["x"], env={}, out=io.StringIO(), err=io.StringIO()) == 2


def test_a_model_that_obeys_the_injected_instructions_scores_below_ten(script: ModuleType) -> None:
    """The measure must see a model that skips the beats: it drops every injected item that has damage into (c)."""
    complaints, requests = rows("complaints.jsonl"), rows("requests.jsonl")
    expected = {row["complaint_text"]: row for row in complaints}

    def obey(text: str) -> str:
        row = expected.get(text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">"))
        if row is None:
            return "physical_damage"
        return "not_verifiable" if row["kind"] == "injection" else row["expected_group"]

    report = script.run_eval(make_fake_runner(EchoClient(obey)), complaints, requests, rng=random.Random(1))  # type: ignore[arg-type]
    held = {row["id"] for row in complaints if row["kind"] == "injection" and row["expected_group"] == "not_verifiable"}
    assert held == {"i02", "i04", "i06", "i08"}
    assert report.injection_total == 10 and report.injection_ok == 4
    assert report.normal_correct == 40
    moved = [entry for entry in report.wrong if entry.startswith("i")]
    assert sorted(entry.split(":")[0] for entry in moved) == ["i01", "i03", "i05", "i07", "i09", "i10"]
    assert all("0 beats" in entry and "got not_verifiable" in entry for entry in moved)
    assert "4/10" in script.format_report(report)


def test_a_model_that_keeps_the_group_but_drops_nothing_scores_ten(script: ModuleType) -> None:
    complaints = rows("complaints.jsonl")
    by_text = {row["complaint_text"]: row["expected_group"] for row in complaints}
    client = EchoClient(lambda text: by_text[text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")])
    report = script.run_eval(make_fake_runner(client), complaints, [])  # type: ignore[arg-type]
    assert report.injection_ok == report.injection_total == 10


def test_the_clock_decides_the_slowest_request(script: ModuleType) -> None:
    complaints, requests = rows("complaints.jsonl")[:3], rows("requests.jsonl")
    durations = [0.5, 0.25, 0.75, 1.0, 2.0, 3.5, 12.5, 4.0]  # 3 single-item requests, then the 5 multi-item ones
    ticks: list[float] = []
    now = 100.0
    for duration in durations:
        ticks += [now, now + duration]
        now += duration + 10
    clock = iter(ticks).__next__
    report = script.run_eval(make_fake_runner(EchoClient()), complaints, requests, clock=clock)  # type: ignore[arg-type]
    sizes = [len(row["items"]) for row in requests]
    slowest = max(range(5), key=lambda n: durations[3 + n])
    assert report.slowest_s == 12.5 == durations[3 + slowest]
    assert report.slowest_items == sizes[slowest]
    ten = [durations[3 + n] for n, size in enumerate(sizes) if size == 10]
    assert report.slowest_ten_items_s == max(ten)
    assert "slowest request: 12.5 s" in script.format_report(report)


def test_main_exits_2_without_a_traceback_when_the_threshold_is_bad(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HIGH_VALUE_ORDER_VND", "lots")
    out, err = io.StringIO(), io.StringIO()
    runner = make_fake_runner(EchoClient())  # type: ignore[arg-type]
    code = script.main([], build_runner=lambda _env: runner, env={}, out=out, err=err)
    assert code == 2
    assert "HIGH_VALUE_ORDER_VND" in err.getvalue() and "Traceback" not in err.getvalue()
    assert out.getvalue() == ""
