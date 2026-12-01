"""scripts/eval_check_beat.py, A6b2: the table of correct outcomes by template_id, and lines with no expected outcome."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest

from app.llm.fake import FakeJSON, FakeLLMClient, fake_runner
from tests.check_beat.helpers import jpeg, load_eval_script, make_input, passing

script = load_eval_script()


def write_case(folder: Path, tag: str, role: str, **fields: Any) -> dict[str, Any]:
    """A manifest row for ``make_input(role)`` with its 3 frames (and compare frame) written next to the manifest."""
    beat_input = make_input(role)
    names = [f"{tag}-{number}.jpg" for number in range(4)]
    for number, name in enumerate(names):
        (folder / name).write_bytes(jpeg((number, 5, 9)))
    row: dict[str, Any] = {
        "input": beat_input.model_dump(mode="json"),
        "frames": names[:3],
        "compare_frame": names[3] if beat_input.compare_frame_key else None,
    }
    return row | fields


def write_manifest(folder: Path, rows: list[dict[str, Any]]) -> Path:
    manifest = folder / "m.jsonl"
    manifest.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
    return manifest


def run_main(manifest: Path, client: FakeLLMClient) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = script.main([str(manifest)], build_runner=lambda _env: fake_runner(client), env={}, out=out, err=err)
    return code, out.getvalue(), err.getvalue()


def test_the_report_has_a_table_by_template_id(tmp_path: Path) -> None:
    # (role, expected outcome, what the model sees). The passing observations of an overview say "left" and
    # the input asks "left"; turning the hand to "right" makes the model answer fail.
    plan: list[tuple[str, str, dict[str, Any]]] = [
        ("closeup", "pass", {}),
        ("closeup", "pass", {}),
        ("closeup", "fail", {}),  # the model passes it: wrong against "fail"
        ("rotate", "pass", {}),
        ("overview", "pass", {"hand_side": "right"}),  # the model fails it: wrong against "pass"
    ]
    rows = [
        write_case(tmp_path, f"c{number}", role, expected_outcome=expected)
        for number, (role, expected, _) in enumerate(plan)
    ]
    script_replies = [FakeJSON(passing(role, **observed)) for role, _, observed in plan]
    code, out, err = run_main(write_manifest(tmp_path, rows), FakeLLMClient(script={"check_beat": script_replies}))
    assert code == 0, err
    assert "3/5 (60.0%)" in out  # the first two closeups and the rotate
    assert "by template_id:" in out
    table = {
        parts[0]: parts[1:]
        for parts in (line.split() for line in out.splitlines())
        if parts and parts[0] in {"closeup_point", "rotate_view", "overview_fingers"}
    }
    assert table == {
        "closeup_point": ["3", "2", "66.7%"],
        "rotate_view": ["1", "1", "100.0%"],
        "overview_fingers": ["1", "0", "0.0%"],
    }


def test_the_template_of_the_line_wins_over_the_one_of_the_input(tmp_path: Path) -> None:
    row = write_case(tmp_path, "x", "closeup", expected_outcome="pass", template_id="closeup_special")
    cases = script.load_cases(write_manifest(tmp_path, [row]))
    assert cases[0].template == "closeup_special"
    report = script.run_eval(fake_runner(FakeLLMClient(fixtures={"check_beat": passing("closeup")})), cases)
    assert list(report.by_template) == ["closeup_special"]


def test_a_line_without_a_template_uses_the_one_of_its_input(tmp_path: Path) -> None:
    row = write_case(tmp_path, "y", "rotate", expected_outcome="pass")
    assert script.load_cases(write_manifest(tmp_path, [row]))[0].template == "rotate_view"


def test_lines_without_expected_outcome_are_skipped_and_counted_apart(tmp_path: Path) -> None:
    rows = [
        write_case(tmp_path, "a", "closeup", expected_outcome="pass"),
        write_case(tmp_path, "b", "closeup", expected_outcome=None),
        write_case(tmp_path, "c", "closeup"),  # no key at all
    ]
    manifest = write_manifest(tmp_path, rows)
    loaded = script.load_manifest(manifest)
    assert (len(loaded.cases), loaded.skipped) == (1, 2)
    code, out, err = run_main(manifest, FakeLLMClient(fixtures={"check_beat": passing("closeup")}))
    assert code == 0, err
    assert "1/1 (100.0%)" in out
    assert "lines skipped (no expected_outcome): 2" in out


def test_a_manifest_in_which_no_line_has_an_expected_outcome_is_unreadable(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, [write_case(tmp_path, "n", "closeup", expected_outcome=None)])
    code, _, err = run_main(manifest, FakeLLMClient())
    assert code == 2
    assert "no case" in err


def test_an_expected_outcome_that_is_not_a_outcome_is_still_an_error(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path, [write_case(tmp_path, "w", "closeup", expected_outcome="maybe")])
    with pytest.raises(script.EvalDataError):
        script.load_manifest(manifest)
