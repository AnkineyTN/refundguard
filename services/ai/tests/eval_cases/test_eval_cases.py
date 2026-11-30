"""The core of scripts/eval_cases.py, run with a fake runner. Nothing here calls a real model."""

from __future__ import annotations

import copy
import importlib.util
import io
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from app.llm.fake import FakeLLMClient, fake_runner
from app.llm.runner import LLMRunner
from app.schemas.generated import AssessInput, LlmTask, VerdictLabel
from tests.assess.helpers import EXAMPLE_INPUT, StubReader, jpeg, observations

SERVICE_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = SERVICE_ROOT / "scripts" / "eval_cases.py"
EXAMPLE_MANIFEST = SERVICE_ROOT / "eval" / "manifest.example.jsonl"
COMPLAINT = "Bánh giao tới bị mẻ miệng, mất sạch sức."
PERSON = "Nguyễn Văn A giữ cái bình"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("eval_cases_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def keys_of(raw: dict[str, Any]) -> list[str]:
    keys = [*raw["reference_image_keys"], *raw["sibling_closeup_keys"]]
    for beat in raw["beats"]:
        for attempt in beat["attempts"]:
            keys.extend(attempt["frame_keys"])
    return keys


def make_row(case_id: str, klass: str, holdout: Any, *, synthetic: bool = False) -> dict[str, Any]:
    raw = copy.deepcopy(EXAMPLE_INPUT)
    raw["complaint_text"] = COMPLAINT
    files = {
        key: ("synthetic-frame.jpg" if synthetic and i == 0 else "frame.jpg") for i, key in enumerate(keys_of(raw))
    }
    return {"case_id": case_id, "class": klass, "holdout": holdout, "input": raw, "files": files, "note": PERSON}


def write_manifest(folder: Path, rows: list[dict[str, Any]]) -> Path:
    (folder / "frame.jpg").write_bytes(jpeg(64, 48))
    (folder / "synthetic-frame.jpg").write_bytes(jpeg(64, 48, (90, 120, 60)))
    path = folder / "manifest.jsonl"
    path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")
    return path


def good_rows() -> list[dict[str, Any]]:
    """Four classes of three cases each; the third case of every class is a holdout case."""
    return [
        make_row(f"{klass}-{number:02d}", klass, number == 3, synthetic=klass == "C")
        for klass in "ABCD"
        for number in range(1, 4)
    ]


def runner_with_client() -> tuple[LLMRunner, FakeLLMClient]:
    client = FakeLLMClient(fixtures={LlmTask.assess: observations()})
    return fake_runner(client), client


def no_runner(_env: Mapping[str, str]) -> LLMRunner:
    raise AssertionError("the runner must not be built")


# --- load_cases and run_eval ------------------------------------------------------------------------------------


def test_load_cases_reads_all_four_classes_and_both_parts(script: ModuleType, tmp_path: Path) -> None:
    cases = script.load_cases(write_manifest(tmp_path, good_rows()))
    assert {case.klass for case in cases} == {"A", "B", "C", "D"}
    assert {case.holdout for case in cases} == {True, False}
    assert all(isinstance(case.assess_input, AssessInput) for case in cases)
    assert all(path.is_file() for case in cases for path in case.files.values())


def test_committed_example_manifest_is_valid(script: ModuleType) -> None:
    cases = script.load_cases(EXAMPLE_MANIFEST)
    assert 2 <= len(cases) <= 4
    assert {case.klass for case in cases} <= {"A", "B", "C", "D"}


def test_run_eval_with_a_fake_runner_covers_every_case(script: ModuleType, tmp_path: Path) -> None:
    cases = script.load_cases(write_manifest(tmp_path, good_rows()))
    runner, client = runner_with_client()
    seen: list[str] = []
    results = script.run_eval(runner, cases, on_result=lambda result: seen.append(result.case_id))
    assert len(results) == len(cases) == len(seen) == len(client.calls)
    assert all(result.error_code is None and result.label is not None for result in results)
    table = script.format_table(results)
    for klass in "ABCD":
        assert f"Lớp {klass}," in table
    assert "latency: median" in table and "cost: total" in table


def test_run_eval_turns_assess_error_into_a_result(script: ModuleType, tmp_path: Path) -> None:
    cases = script.load_cases(write_manifest(tmp_path, good_rows()[:2]))
    runner, _client = runner_with_client()
    broken = StubReader(broken={key: OSError("disk") for key in cases[0].files})
    results = script.run_eval(runner, cases, reader_for=lambda case: broken if case is cases[0] else StubReader())
    assert results[0].error_code == "internal_error" and results[0].label is None
    assert results[1].error_code is None


# --- manifest errors --------------------------------------------------------------------------------------------


def bad_rows() -> list[dict[str, Any]]:
    missing_key = make_row("E-missing-key", "A", False)
    del missing_key["files"][next(iter(missing_key["files"]))]
    missing_file = make_row("E-missing-file", "B", False)
    missing_file["files"][next(iter(missing_file["files"]))] = "nowhere.jpg"
    bad_input = make_row("E-bad-input", "D", False)
    bad_input["input"]["tier"] = "huge"
    return [
        make_row("E-class", "Z", False),
        missing_key,
        missing_file,
        bad_input,
        make_row("E-no-synthetic", "C", False, synthetic=False),
        make_row("E-holdout", "A", "yes"),
        make_row("E-class", "A", False),
        make_row("OK-1", "A", False),
    ]


def test_bad_manifest_reports_every_problem_line(script: ModuleType, tmp_path: Path) -> None:
    path = write_manifest(tmp_path, bad_rows())
    with pytest.raises(script.EvalDataError) as caught:
        script.load_cases(path)
    text = "\n".join(caught.value.errors)
    assert "line 1 (E-class): class must be one of" in text
    assert "line 2 (E-missing-key): input uses the key" in text
    assert "line 3 (E-missing-file): missing file nowhere.jpg" in text
    assert "line 4 (E-bad-input): input.tier" in text
    assert "line 5 (E-no-synthetic): a class C case needs a file with 'synthetic'" in text
    assert "line 6 (E-holdout): holdout must be true or false" in text
    assert "line 7 (E-class): case_id is used by an earlier line" in text
    assert "OK-1" not in text
    assert COMPLAINT not in text


def test_not_json_and_empty_manifest_are_errors(script: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "manifest.jsonl"
    path.write_text("{oops\n[1]\n", encoding="utf-8")
    with pytest.raises(script.EvalDataError) as caught:
        script.load_cases(path)
    assert len(caught.value.errors) == 2
    path.write_text("\n", encoding="utf-8")
    with pytest.raises(script.EvalDataError, match="has no case"):
        script.load_cases(path)
    with pytest.raises(script.EvalDataError, match="cannot read"):
        script.load_cases(tmp_path / "absent.jsonl")


def test_main_exits_2_on_a_bad_manifest_without_building_a_runner(script: ModuleType, tmp_path: Path) -> None:
    path = write_manifest(tmp_path, bad_rows())
    err = io.StringIO()
    code = script.main([str(path), "--yes"], build_runner=no_runner, env={}, out=io.StringIO(), err=err)
    assert code == 2
    lines = [line for line in err.getvalue().splitlines() if line.startswith("error:")]
    assert len(lines) >= 7


# --- dry run, confirmation, filters -----------------------------------------------------------------------------


def test_dry_run_counts_cases_and_calls_nothing(script: ModuleType, tmp_path: Path) -> None:
    path = write_manifest(tmp_path, good_rows())
    out = io.StringIO()
    code = script.main([str(path), "--dry-run", "--yes"], build_runner=no_runner, env={}, out=out, err=io.StringIO())
    assert code == 0
    assert "12 cases (A 3, B 3, C 3, D 3)" in out.getvalue()
    assert "at most 12 model calls" in out.getvalue()


def test_without_yes_it_stops_with_code_2_and_reads_no_key(script: ModuleType, tmp_path: Path) -> None:
    path = write_manifest(tmp_path, good_rows())
    err = io.StringIO()
    code = script.main([str(path)], build_runner=no_runner, env={}, out=io.StringIO(), err=err)
    assert code == 2
    assert "--yes" in err.getvalue() and "12 cases" in err.getvalue()


def test_bad_arguments_exit_2(script: ModuleType, tmp_path: Path) -> None:
    path = write_manifest(tmp_path, good_rows())
    for extra in (["--class", "X"], ["--limit", "0"], ["--split", "nope"]):
        code = script.main([str(path), "--dry-run", *extra], build_runner=no_runner, env={}, err=io.StringIO())
        assert code == 2


def test_select_cases_filters_by_split_class_and_limit(script: ModuleType, tmp_path: Path) -> None:
    cases = script.load_cases(write_manifest(tmp_path, good_rows()))
    holdout = script.select_cases(cases, split="holdout")
    assert [case.case_id for case in holdout] == ["A-03", "B-03", "C-03", "D-03"]
    tune = script.select_cases(cases, split="tune", classes=["A", "C"])
    assert [case.case_id for case in tune] == ["A-01", "A-02", "C-01", "C-02"]
    assert len(script.select_cases(cases, limit=5)) == 5
    assert [case.case_id for case in script.select_cases(cases, split="tune", classes=["D"], limit=1)] == ["D-01"]
    assert len(script.select_cases(cases)) == 12


def test_main_runs_only_the_selected_cases(script: ModuleType, tmp_path: Path) -> None:
    path = write_manifest(tmp_path, good_rows())
    runner, client = runner_with_client()
    out = io.StringIO()
    code = script.main(
        [str(path), "--yes", "--split", "tune", "--class", "A,C", "--limit", "3"],
        build_runner=lambda _env: runner,
        env={},
        out=out,
        err=io.StringIO(),
    )
    assert code == 1  # the fake observations leave class C "trusted", so a class misses its threshold
    assert len(client.calls) == 3
    assert "(3 cases)" in out.getvalue()


def test_missing_key_is_a_configuration_error(script: ModuleType, tmp_path: Path) -> None:
    path = write_manifest(tmp_path, good_rows())
    err = io.StringIO()
    code = script.main([str(path), "--yes"], env={"LLM_PROVIDER": "anthropic"}, out=io.StringIO(), err=err)
    assert code == 2
    assert err.getvalue().startswith("error:")


# --- --out ------------------------------------------------------------------------------------------------------


def test_out_file_has_no_complaint_name_or_image(script: ModuleType, tmp_path: Path) -> None:
    path = write_manifest(tmp_path, good_rows()[:3])
    runner, _client = runner_with_client()
    target = tmp_path / "results" / "run.jsonl"
    code = script.main(
        [str(path), "--yes", "--out", str(target)],
        build_runner=lambda _env: runner,
        env={},
        out=io.StringIO(),
        err=io.StringIO(),
    )
    assert code == 0  # class A only: no suspected_fake, within its 10% ceiling
    text = target.read_text(encoding="utf-8")
    rows = [json.loads(line) for line in text.splitlines()]
    assert len(rows) == 3
    assert set(rows[0]) == {
        "case_id",
        "class",
        "holdout",
        "label",
        "trust_score",
        "hard_rules",
        "signals",
        "latency_s",
        "cost_usd",
        "error_code",
    }
    assert len(rows[0]["signals"]) == 6
    for forbidden in (COMPLAINT, PERSON, "frames/", "references/", "summary", "base64"):
        assert forbidden not in text


# --- exit codes 0, 1 and 2 --------------------------------------------------------------------------------------


def rows_with_counts(counts: Mapping[str, int]) -> list[dict[str, Any]]:
    return [
        make_row(f"{klass}-{number:02d}", klass, number == count, synthetic=klass == "C")
        for klass, count in counts.items()
        for number in range(1, count + 1)
    ]


def run_main_with_labels(
    script: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    counts: Mapping[str, int],
    labels: Mapping[str, int],
    extra: Sequence[str] = (),
) -> tuple[int, str, str]:
    """Run ``main`` where the first ``labels[klass]`` cases of a class count for its metric; the rest do not.

    ``labels[klass] = -1`` makes every case of the class fail with an ``AssessError``.
    """
    path = write_manifest(tmp_path, rows_with_counts(counts))

    def fake_run_eval(_runner: LLMRunner, cases: Sequence[Any], **_kwargs: Any) -> list[Any]:
        results = []
        for case in cases:
            counted = labels[case.klass]
            number = int(case.case_id.split("-")[1])
            if counted == -1:
                label = None
            elif case.klass == "A":
                label = VerdictLabel.suspected_fake if number <= counted else VerdictLabel.trusted
            else:
                label = VerdictLabel.need_more_evidence if number <= counted else VerdictLabel.trusted
            results.append(result(script, case.klass, label, holdout=case.holdout, n=number))
        return results

    monkeypatch.setattr(script, "run_eval", fake_run_eval)
    out, err = io.StringIO(), io.StringIO()
    runner, _client = runner_with_client()
    code = script.main([str(path), "--yes", *extra], build_runner=lambda _env: runner, env={}, out=out, err=err)
    return code, out.getvalue(), err.getvalue()


def test_exit_0_when_every_class_passes_including_one_exactly_at_its_threshold(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # A: 1/10 suspected is exactly 10%; C: 7/10 not trusted is exactly 70%.
    code, out, _err = run_main_with_labels(
        script, monkeypatch, tmp_path, {"A": 10, "B": 2, "C": 10, "D": 2}, {"A": 1, "B": 2, "C": 7, "D": 2}
    )
    assert code == 0
    for klass in "ABCD":
        assert f"Lớp {klass}," in out


def test_exit_1_when_a_class_misses_its_threshold_and_the_table_is_still_printed(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    code, out, err = run_main_with_labels(
        script, monkeypatch, tmp_path, {"A": 2, "B": 2, "C": 10, "D": 2}, {"A": 0, "B": 2, "C": 6, "D": 2}
    )
    assert code == 1
    for klass in "ABCD":
        assert f"Lớp {klass}," in out
    assert "latency: median" in out
    assert "below threshold: C" in err


def test_exit_1_for_a_class_whose_cases_all_failed(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    code, out, _err = run_main_with_labels(script, monkeypatch, tmp_path, {"A": 2, "B": 2}, {"A": -1, "B": 2})
    assert code == 1
    assert "Lớp A," in out


def test_a_class_filtered_out_does_not_change_the_exit_code(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # C would miss its threshold, but --class B leaves it out, so only B counts.
    code, _out, _err = run_main_with_labels(
        script, monkeypatch, tmp_path, {"B": 2, "C": 10}, {"B": 2, "C": 0}, extra=["--class", "B"]
    )
    assert code == 0


def test_threshold_is_checked_on_the_split_that_ran(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Class B: cases 1..4, the 4th is holdout. Only case 4 is not counted, so tune passes and holdout fails.
    counts, labels = {"B": 4}, {"B": 3}
    assert run_main_with_labels(script, monkeypatch, tmp_path, counts, labels, ["--split", "tune"])[0] == 0
    other = tmp_path / "holdout"
    other.mkdir()
    assert run_main_with_labels(script, monkeypatch, other, counts, labels, ["--split", "holdout"])[0] == 1


def test_exit_2_on_an_unexpected_runner_error_without_a_traceback_or_the_key(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = write_manifest(tmp_path, good_rows())
    secret = "sk-secret-value"

    def boom(*_args: Any, **_kwargs: Any) -> list[Any]:
        raise RuntimeError(f"broken with {secret}")

    monkeypatch.setattr(script, "run_eval", boom)
    runner, _client = runner_with_client()
    err = io.StringIO()
    env = {"TK_ANTHROPIC_API_KEY": secret}
    code = script.main([str(path), "--yes"], build_runner=lambda _env: runner, env=env, out=io.StringIO(), err=err)
    assert code == 2
    assert err.getvalue().strip() == "error: unexpected RuntimeError"


def test_dry_run_on_a_bad_manifest_exits_2_and_never_builds_a_runner(script: ModuleType, tmp_path: Path) -> None:
    path = write_manifest(tmp_path, bad_rows())
    err = io.StringIO()
    code = script.main([str(path), "--dry-run"], build_runner=no_runner, env={}, out=io.StringIO(), err=err)
    assert code == 2
    assert "no model was called" in err.getvalue()


def test_dry_run_on_a_good_manifest_is_0_even_if_it_would_fail(script: ModuleType, tmp_path: Path) -> None:
    path = write_manifest(tmp_path, good_rows())
    code = script.main([str(path), "--dry-run"], build_runner=no_runner, env={}, out=io.StringIO(), err=io.StringIO())
    assert code == 0


# --- the table --------------------------------------------------------------------------------------------------


def result(script: ModuleType, klass: str, label: VerdictLabel | None, *, holdout: bool = False, n: int = 0) -> Any:
    return script.CaseResult(
        case_id=f"{klass}-{n}",
        klass=klass,
        holdout=holdout,
        label=label,
        trust_score=None if label is None else 50,
        hard_rules=(),
        signals={},
        latency_s=1.0 + n / 100,
        cost_usd_micros=2000,
        error_code=None if label else "internal_error",
    )


def batch(script: ModuleType, klass: str, labels: Sequence[VerdictLabel | None], holdout: bool = False) -> list[Any]:
    return [result(script, klass, label, holdout=holdout, n=i) for i, label in enumerate(labels)]


def test_class_a_metric_is_suspected_fake_share_with_exact_threshold(script: ModuleType) -> None:
    ok = [VerdictLabel.suspected_fake] + [VerdictLabel.trusted] * 9
    hits, total = script.metric_hits("A", batch(script, "A", ok))
    assert (hits, total) == (1, 10) and script.meets_threshold("A", hits, total)
    worse = [VerdictLabel.suspected_fake] * 2 + [VerdictLabel.trusted] * 8
    hits, total = script.metric_hits("A", batch(script, "A", worse))
    assert (hits, total) == (2, 10) and not script.meets_threshold("A", hits, total)


@pytest.mark.parametrize(("klass", "percent", "total"), [("B", 95, 20), ("C", 70, 10), ("D", 85, 20)])
def test_classes_b_c_d_count_not_trusted_and_pass_exactly_at_the_threshold(
    script: ModuleType, klass: str, percent: int, total: int
) -> None:
    need = total * percent // 100
    at_edge = [VerdictLabel.need_more_evidence] * need + [VerdictLabel.trusted] * (total - need)
    hits, count = script.metric_hits(klass, batch(script, klass, at_edge))
    assert (hits, count) == (need, total) and script.meets_threshold(klass, hits, count)
    below = [VerdictLabel.suspected_fake] * (need - 1) + [VerdictLabel.trusted] * (total - need + 1)
    hits, count = script.metric_hits(klass, batch(script, klass, below))
    assert not script.meets_threshold(klass, hits, count)


def test_table_shows_errors_next_to_the_metric_and_leaves_them_out_of_the_denominator(script: ModuleType) -> None:
    labels: list[VerdictLabel | None] = [VerdictLabel.trusted, VerdictLabel.suspected_fake, None]
    table = script.format_table(batch(script, "B", labels))
    row = next(line for line in table.splitlines() if line.strip().startswith("all") and "B-2" in line)
    assert "không trusted 1/2 (50%)" in row
    assert "chưa đạt" in row
    assert "errors 1 (B-2: internal_error)" in row
    assert "cases 3" in row


def test_table_handles_a_class_without_cases_and_splits_holdout_from_tune(script: ModuleType) -> None:
    results = batch(script, "A", [VerdictLabel.trusted] * 3) + batch(script, "A", [VerdictLabel.suspected_fake], True)
    lines = script.format_table(results).splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("Lớp A"))
    all_row, holdout_row, tune_row = lines[start + 1 : start + 4]
    assert "cases 4" in all_row and "suspected_fake 1/4 (25%)" in all_row and "chưa đạt" in all_row
    assert "cases 1" in holdout_row and "suspected_fake 1/1 (100%)" in holdout_row
    assert "cases 3" in tune_row and "suspected_fake 0/3 (0%)" in tune_row and "đạt" in tune_row
    start_b = next(i for i, line in enumerate(lines) if line.startswith("Lớp B"))
    assert all("no case" in line for line in lines[start_b + 1 : start_b + 4])


def test_table_with_only_failed_cases_gives_no_percentage(script: ModuleType) -> None:
    table = script.format_table(batch(script, "C", [None, None]))
    assert "n/a" in table and "errors 2" in table


def test_footer_has_median_p90_and_costs(script: ModuleType) -> None:
    results = [
        script.CaseResult("A-1", "A", False, VerdictLabel.trusted, 90, (), {}, seconds, 1_000_000)
        for seconds in range(1, 11)
    ]
    footer = script.format_table(results).splitlines()[-2:]
    assert footer[0] == "latency: median 5.50 s, p90 9.00 s (10 cases)"
    assert footer[1] == "cost: total 10.0000 USD, average 1.0000 USD per case"


# --- holdout share ----------------------------------------------------------------------------------------------


def holdout_cases(script: ModuleType, tmp_path: Path, layout: Mapping[str, tuple[int, int]]) -> list[Any]:
    rows = [
        make_row(f"{klass}-{i}", klass, i < held, synthetic=klass == "C")
        for klass, (held, total) in layout.items()
        for i in range(total)
    ]
    return list(script.load_cases(write_manifest(tmp_path, rows)))


def test_warns_when_the_holdout_share_of_a_class_is_outside_25_to_40_percent(
    script: ModuleType, tmp_path: Path
) -> None:
    cases = holdout_cases(script, tmp_path, {"A": (1, 4), "B": (0, 5), "C": (2, 5), "D": (3, 5)})
    warnings = script.holdout_warnings(cases)
    assert len(warnings) == 2
    assert "class B" in warnings[0] and "class D" in warnings[1]  # 25% (A) and 40% (C) are inside the range


def test_warning_is_printed_by_main_and_classes_without_cases_are_not_warned(
    script: ModuleType, tmp_path: Path
) -> None:
    path = write_manifest(tmp_path, [make_row("A-1", "A", False)])
    err = io.StringIO()
    assert script.main([str(path), "--dry-run"], build_runner=no_runner, env={}, out=io.StringIO(), err=err) == 0
    assert "class A keeps 0/1" in err.getvalue() and "class B" not in err.getvalue()


def test_pytest_collects_only_the_tests_folder() -> None:
    config = (SERVICE_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'testpaths = ["tests"]' in config
