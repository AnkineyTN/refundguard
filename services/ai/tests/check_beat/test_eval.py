"""The core of scripts/eval_check_beat.py, run with a fake runner (the script never runs against the real API here)."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest

from app.llm.fake import FakeJSON, FakeLLMClient, FakeTimeout, fake_runner
from app.schemas.generated import BeatCheckOutcome
from tests.check_beat.helpers import (
    COMPARE_KEY,
    frames_for,
    jpeg,
    load_eval_script,
    make_input,
    passing,
)

script = load_eval_script()


def case(name: str, expected: str, **observation_overrides: Any) -> tuple[Any, Any]:
    beat_input = make_input("closeup")
    return (
        script.EvalCase(name, beat_input, BeatCheckOutcome(expected), {}),
        FakeJSON(passing("closeup", **observation_overrides)),
    )


def test_run_eval_counts_correct_wrong_and_errors() -> None:
    pairs = [
        case("a", "pass"),
        case("b", "fail", pointing_from="left"),
        case("c", "pass", pointing_from="left"),  # the model sees a wrong direction, the case expected a pass
    ]
    client = FakeLLMClient(
        script={"check_beat": [pairs[0][1], pairs[1][1], pairs[2][1], FakeTimeout()] + [FakeTimeout()] * 5}
    )
    cases = [pair[0] for pair in pairs] + [script.EvalCase("d", make_input("closeup"), BeatCheckOutcome.pass_, {})]
    ticks = iter(float(n) for n in range(100))
    report = script.run_eval(
        fake_runner(client),
        cases,
        reader_for=lambda c: frames_for(c.beat_input),
        clock=lambda: next(ticks),
    )
    assert (report.total, report.correct, report.errors) == (4, 2, 1)
    assert report.correct_pct == 50.0
    assert report.median_s == 1.0
    assert len(report.usages) >= 4
    assert any(entry.startswith("c ") for entry in report.wrong)
    assert any("llm_timeout" in entry for entry in report.wrong)
    text = script.format_report(report)
    assert "2/4 (50.0%)" in text and "median time" in text and "USD" in text


def test_load_cases_reads_the_manifest_and_the_files(tmp_path: Path) -> None:
    beat_input = make_input("closeup")
    for number, key in enumerate([*beat_input.frame_keys, COMPARE_KEY]):
        (tmp_path / f"f{number}.jpg").write_bytes(jpeg((number, number, number)))
    row = {
        "input": beat_input.model_dump(mode="json"),
        "frames": ["f0.jpg", "f1.jpg", "f2.jpg"],
        "compare_frame": "f3.jpg",
        "expected_outcome": "pass",
    }
    manifest = tmp_path / "manifest.jsonl"
    manifest.write_text(json.dumps(row) + "\n\n", encoding="utf-8")
    cases = script.load_cases(manifest)
    assert len(cases) == 1 and cases[0].expected_outcome is BeatCheckOutcome.pass_
    reader = script.FileFrameReader(cases[0].files)
    assert reader.read(beat_input.frame_keys[1]) == (tmp_path / "f1.jpg").read_bytes()
    assert reader.read(COMPARE_KEY) == (tmp_path / "f3.jpg").read_bytes()
    report = script.run_eval(fake_runner(FakeLLMClient(fixtures={"check_beat": passing("closeup")})), cases)
    assert report.correct == 1


@pytest.mark.parametrize(
    "mutate",
    [
        lambda row: row.pop("expected_outcome"),
        lambda row: row.update(frames=["f0.jpg"]),
        lambda row: row.update(compare_frame=None),
        lambda row: row.update(frames=["f0.jpg", "f1.jpg", "missing.jpg"]),
    ],
)
def test_load_cases_rejects_bad_lines(tmp_path: Path, mutate: Any) -> None:
    beat_input = make_input("closeup")
    for number in range(4):
        (tmp_path / f"f{number}.jpg").write_bytes(jpeg((1, 2, 3)))
    row: dict[str, Any] = {
        "input": beat_input.model_dump(mode="json"),
        "frames": ["f0.jpg", "f1.jpg", "f2.jpg"],
        "compare_frame": "f3.jpg",
        "expected_outcome": "pass",
    }
    mutate(row)
    manifest = tmp_path / "manifest.jsonl"
    manifest.write_text(json.dumps(row), encoding="utf-8")
    with pytest.raises(script.EvalDataError):
        script.load_cases(manifest)


def test_main_reports_usage_and_missing_configuration(tmp_path: Path) -> None:
    out, err = io.StringIO(), io.StringIO()
    assert script.main([], out=out, err=err, env={}) == 2
    assert "usage" in err.getvalue()
    err = io.StringIO()
    assert script.main([str(tmp_path / "nope.jsonl")], out=out, err=err, env={}) == 2
    assert "error:" in err.getvalue()


def test_main_runs_with_a_fake_runner(tmp_path: Path) -> None:
    beat_input = make_input("rotate")
    for number in range(4):
        (tmp_path / f"f{number}.jpg").write_bytes(jpeg((9, number, 3)))
    row = {
        "input": beat_input.model_dump(mode="json"),
        "frames": ["f0.jpg", "f1.jpg", "f2.jpg"],
        "compare_frame": "f3.jpg",
        "expected_outcome": "pass",
    }
    manifest = tmp_path / "m.jsonl"
    manifest.write_text(json.dumps(row), encoding="utf-8")
    out, err = io.StringIO(), io.StringIO()
    client = FakeLLMClient(fixtures={"check_beat": passing("rotate")})
    code = script.main([str(manifest)], build_runner=lambda _env: fake_runner(client), env={}, out=out, err=err)
    assert code == 0, err.getvalue()
    assert "1/1 (100.0%)" in out.getvalue()
