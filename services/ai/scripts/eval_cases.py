"""Manual evaluation of ``assess`` on a set of cases, by the 4 classes A-D of docs/plan.md section 8 (task A6).

It reads a manifest in JSON Lines that people prepare. One line is one item to assess:

    {"case_id": "C-07", "class": "C", "holdout": false, "input": {<AssessInput>},
     "files": {"<s3_key>": "path/to/photo.jpg"}, "note": "..."}

- ``class`` is ``A``, ``B``, ``C`` or ``D`` (genuine; staged image shot off a screen; edited frames; wrong object or
  wrong challenge, see plan.md section 8).
- Every S3 key of ``input`` (the frames of every attempt, ``reference_image_keys``, ``sibling_closeup_keys``) must be a
  key of ``files``. Relative paths are read from the folder of the manifest.
- A class C case needs at least one file with ``synthetic`` in its name (the rule of plan.md section 8).
- ``holdout: true`` marks the share kept apart (about one third of every class), not used to tune prompts.

Every problem of the manifest is reported, then the script exits with code 2 before any model call.

    uv run --env-file .env python scripts/eval_cases.py <manifest.jsonl> [--split all|holdout|tune] [--class A,C]
        [--limit N] [--out results.jsonl] [--dry-run] [--yes]

Run it from ``services/ai``. EVERY RUN COSTS REAL MONEY (one call to the model of ``input.tier`` per case), so without
``--yes`` it only prints the number of calls and stops. pytest and CI never run this script against the real API: the
tests call ``load_cases`` and ``run_eval`` with a fake runner.

Exit codes: 0 every class that ran reaches its threshold (a dry run also gives 0); 1 at least one class misses its
threshold; 2 bad manifest, bad arguments, missing configuration, no ``--yes`` or an unexpected error. The threshold is
checked on the "all" row of each class, over the cases that ran (so ``--split`` is respected), with failed cases
(``AssessError``) left out of the denominator. A class whose cases all failed has a denominator of 0 and does not pass.
A class with no case left by ``--class`` or ``--limit`` is skipped.
The API key is never printed, and the ``--out`` file holds no photo and no complaint text.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TextIO

# The script lives in scripts/, so put the service root (the parent of scripts/) on the import path.
_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(_SERVICE_ROOT))

from pydantic import ValidationError

from app.assess import AssessError, FrameReader, assess
from app.llm.errors import LLMConfigError
from app.llm.factory import build_llm_runner
from app.llm.runner import LLMRunner
from app.schemas.generated import AssessInput, LlmUsage, Verdict, VerdictLabel

CLASSES = ("A", "B", "C", "D")
SPLITS = ("all", "holdout", "tune")
SYNTHETIC_MARK = "synthetic"
HOLDOUT_MIN_PCT = 25.0
HOLDOUT_MAX_PCT = 40.0

CLASS_TITLES = {
    "A": "A, hồ sơ thật (không được gắn nghi giả)",
    "B": "B, ảnh dựng sẵn chụp lại từ màn hình (phải không trusted)",
    "C": "C, tấn công thích ứng: khung hình bị sửa (phải không trusted)",
    "D": "D, sai vật hoặc sai thử thách (phải không trusted)",
}


@dataclass(frozen=True)
class Threshold:
    """What a class must reach. ``at_most`` limits a share from above (class A), else it is a floor."""

    metric: str
    percent: int
    at_most: bool


THRESHOLDS: dict[str, Threshold] = {
    "A": Threshold("suspected_fake", 10, at_most=True),
    "B": Threshold("không trusted", 95, at_most=False),
    "C": Threshold("không trusted", 70, at_most=False),
    "D": Threshold("không trusted", 85, at_most=False),
}


class EvalDataError(Exception):
    """The manifest or a file it names has problems. ``errors`` lists all of them. Exit code 2."""

    def __init__(self, errors: Sequence[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = list(errors)


@dataclass(frozen=True)
class EvalCase:
    case_id: str
    klass: str
    holdout: bool
    assess_input: AssessInput
    files: Mapping[str, Path]
    """S3 key -> file on disk, for every key the case uses."""
    note: str = ""

    @property
    def has_frames(self) -> bool:
        """Whether ``assess`` will call the model: it does not when no frame was captured."""
        return any(attempt.frame_keys for beat in self.assess_input.beats for attempt in beat.attempts)


class FileFrameReader:
    """A ``FrameReader`` over the files of one case."""

    def __init__(self, files: Mapping[str, Path]) -> None:
        self._files = files

    def read(self, s3_key: str) -> bytes:
        return self._files[s3_key].read_bytes()


@dataclass(frozen=True)
class CaseResult:
    """The outcome of one case. It holds no photo, no complaint text and no name."""

    case_id: str
    klass: str
    holdout: bool
    label: VerdictLabel | None
    trust_score: int | None
    hard_rules: tuple[str, ...]
    signals: Mapping[str, str]
    latency_s: float
    cost_usd_micros: int
    error_code: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "class": self.klass,
            "holdout": self.holdout,
            "label": self.label.value if self.label else None,
            "trust_score": self.trust_score,
            "hard_rules": list(self.hard_rules),
            "signals": dict(self.signals),
            "latency_s": round(self.latency_s, 3),
            "cost_usd": self.cost_usd_micros / 1_000_000,
            "error_code": self.error_code,
        }


def _cost_micros(usages: Sequence[LlmUsage]) -> int:
    return sum(usage.cost_usd_micros for usage in usages)


def _s3_keys(assess_input: AssessInput) -> list[str]:
    keys = [*assess_input.reference_image_keys, *assess_input.sibling_closeup_keys]
    for beat in assess_input.beats:
        for attempt in beat.attempts:
            keys.extend(attempt.frame_keys)
    return list(dict.fromkeys(keys))


def _parse_line(number: int, line: str, base: Path, seen: set[str]) -> tuple[EvalCase | None, list[str]]:
    where = f"line {number}"
    try:
        row = json.loads(line)
    except ValueError:
        return None, [f"{where}: not valid JSON"]
    if not isinstance(row, dict):
        return None, [f"{where}: a line must be a JSON object"]

    errors: list[str] = []
    case_id = row.get("case_id")
    if not isinstance(case_id, str) or not case_id.strip():
        errors.append(f"{where}: case_id must be a non-empty string")
        case_id = None
    else:
        where = f"line {number} ({case_id})"
        if case_id in seen:
            errors.append(f"{where}: case_id is used by an earlier line")
        seen.add(case_id)

    klass = row.get("class")
    if klass not in CLASSES:
        errors.append(f"{where}: class must be one of {', '.join(CLASSES)}")
    holdout = row.get("holdout")
    if not isinstance(holdout, bool):
        errors.append(f"{where}: holdout must be true or false")
    note = row.get("note", "")
    if not isinstance(note, str):
        errors.append(f"{where}: note must be a string")
        note = ""

    assess_input: AssessInput | None = None
    try:
        assess_input = AssessInput.model_validate(row.get("input"))
    except ValidationError as error:
        # Only the location and kind of each problem: the message of Pydantic would quote the complaint text.
        for detail in error.errors(include_input=False, include_url=False)[:5]:
            location = ".".join(str(part) for part in detail["loc"]) or "input"
            errors.append(f"{where}: input.{location}: {detail['type']}")

    raw_files = row.get("files")
    files: dict[str, Path] = {}
    if not isinstance(raw_files, dict) or not all(isinstance(v, str) and v for v in raw_files.values()):
        errors.append(f"{where}: files must map each S3 key to a file path")
    else:
        files = {str(key): base / value for key, value in raw_files.items()}

    if assess_input is not None and isinstance(raw_files, dict):
        for key in _s3_keys(assess_input):
            if key not in files:
                errors.append(f"{where}: input uses the key {key} but files has no entry for it")
            elif not files[key].is_file():
                errors.append(f"{where}: missing file {files[key].name} (for {key})")
        if klass == "C" and not any(SYNTHETIC_MARK in path.name.lower() for path in files.values()):
            errors.append(f"{where}: a class C case needs a file with '{SYNTHETIC_MARK}' in its name")

    if errors or assess_input is None or case_id is None or not isinstance(holdout, bool):
        return None, errors
    return EvalCase(case_id, str(klass), holdout, assess_input, files, note), errors


def load_cases(manifest: Path) -> list[EvalCase]:
    """Read the manifest. Raises ``EvalDataError`` listing every problem of every line."""
    try:
        lines = manifest.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise EvalDataError([f"cannot read {manifest.name}: {error.strerror or error}"]) from error
    cases: list[EvalCase] = []
    errors: list[str] = []
    seen: set[str] = set()
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        case, line_errors = _parse_line(number, line, manifest.parent, seen)
        errors.extend(line_errors)
        if case is not None:
            cases.append(case)
    if not errors and not cases:
        errors.append(f"{manifest.name} has no case")
    if errors:
        raise EvalDataError(errors)
    return cases


def select_cases(
    cases: Sequence[EvalCase], *, split: str = "all", classes: Sequence[str] | None = None, limit: int | None = None
) -> list[EvalCase]:
    """Filter by split and class, then keep the first ``limit`` cases."""
    chosen = [
        case
        for case in cases
        if (split == "all" or (split == "holdout") == case.holdout) and (not classes or case.klass in classes)
    ]
    return chosen if limit is None else chosen[: max(limit, 0)]


def holdout_warnings(cases: Sequence[EvalCase]) -> list[str]:
    """One warning per class whose share of holdout cases is outside 25-40% (plan.md: about one third)."""
    warnings: list[str] = []
    for klass in CLASSES:
        of_class = [case for case in cases if case.klass == klass]
        if not of_class:
            continue
        holdout = sum(case.holdout for case in of_class)
        share = 100.0 * holdout / len(of_class)
        if not HOLDOUT_MIN_PCT <= share <= HOLDOUT_MAX_PCT:
            warnings.append(
                f"warning: class {klass} keeps {holdout}/{len(of_class)} ({share:.0f}%) cases as holdout; "
                f"aim for {HOLDOUT_MIN_PCT:.0f}-{HOLDOUT_MAX_PCT:.0f}% (about one third)"
            )
    return warnings


def _result_from_verdict(case: EvalCase, verdict: Verdict, latency_s: float) -> CaseResult:
    return CaseResult(
        case_id=case.case_id,
        klass=case.klass,
        holdout=case.holdout,
        label=verdict.label,
        trust_score=verdict.trust_score,
        hard_rules=tuple(rule.code.value for rule in verdict.hard_rules),
        signals={signal.key.value: signal.status.value for signal in verdict.signals},
        latency_s=latency_s,
        cost_usd_micros=_cost_micros(verdict.llm_usage),
    )


def run_eval(
    runner: LLMRunner,
    cases: Sequence[EvalCase],
    *,
    reader_for: Callable[[EvalCase], FrameReader] = lambda case: FileFrameReader(case.files),
    clock: Callable[[], float] = time.perf_counter,
    on_result: Callable[[CaseResult], None] | None = None,
) -> list[CaseResult]:
    """Run every case through ``assess``. An ``AssessError`` becomes a result with ``error_code``."""
    results: list[CaseResult] = []
    for case in cases:
        started = clock()
        try:
            verdict = assess(case.assess_input, runner, images=reader_for(case))
        except AssessError as error:
            result = CaseResult(
                case.case_id,
                case.klass,
                case.holdout,
                None,
                None,
                (),
                {},
                clock() - started,
                _cost_micros(error.usages),
                error_code=error.code.value,
            )
        else:
            result = _result_from_verdict(case, verdict, clock() - started)
        results.append(result)
        if on_result is not None:
            on_result(result)
    return results


@dataclass
class Row:
    """One row of the table: the results of one class in one part (all, holdout or tune)."""

    name: str
    results: list[CaseResult] = field(default_factory=list)

    @property
    def valid(self) -> list[CaseResult]:
        return [result for result in self.results if result.error_code is None]

    @property
    def errors(self) -> list[CaseResult]:
        return [result for result in self.results if result.error_code is not None]


def metric_hits(klass: str, results: Sequence[CaseResult]) -> tuple[int, int]:
    """(cases counted by the metric of the class, cases in the denominator). Failed cases are left out."""
    valid = [result for result in results if result.error_code is None]
    if klass == "A":
        hits = sum(result.label is VerdictLabel.suspected_fake for result in valid)
    else:
        hits = sum(result.label is not VerdictLabel.trusted for result in valid)
    return hits, len(valid)


def meets_threshold(klass: str, hits: int, total: int) -> bool:
    """Integer arithmetic, so a value exactly on the threshold passes."""
    threshold = THRESHOLDS[klass]
    if threshold.at_most:
        return hits * 100 <= threshold.percent * total
    return hits * 100 >= threshold.percent * total


def failing_classes(results: Sequence[CaseResult]) -> list[str]:
    """Classes that ran and miss their threshold. A class with no result is skipped; one with only failures fails."""
    failing: list[str] = []
    for klass in CLASSES:
        class_results = [result for result in results if result.klass == klass]
        if not class_results:
            continue
        hits, total = metric_hits(klass, class_results)
        if total == 0 or not meets_threshold(klass, hits, total):
            failing.append(klass)
    return failing


def _fraction(hits: int, total: int) -> str:
    return f"{hits}/{total} ({100 * hits / total:.0f}%)"


def _format_row(klass: str, row: Row) -> str:
    label = f"  {row.name:<8}"
    if not row.results:
        return f"{label} no case"
    counts = Counter(result.label.value for result in row.valid if result.label)
    by_label = ", ".join(f"{value.value} {counts.get(value.value, 0)}" for value in VerdictLabel)
    hits, total = metric_hits(klass, row.results)
    threshold = THRESHOLDS[klass]
    comparison = "<=" if threshold.at_most else ">="
    if total:
        verdict = "đạt" if meets_threshold(klass, hits, total) else "chưa đạt"
        metric = f"{threshold.metric} {_fraction(hits, total)}, ngưỡng {comparison} {threshold.percent}%: {verdict}"
    else:
        metric = f"{threshold.metric} n/a (no valid case), ngưỡng {comparison} {threshold.percent}%"
    failed = row.errors
    errors = f"errors {len(failed)}"
    if failed:
        errors += " (" + ", ".join(f"{result.case_id}: {result.error_code}" for result in failed) + ")"
    return f"{label} cases {len(row.results)} | {by_label} | {metric} | {errors}"


def p90(values: Sequence[float]) -> float:
    """The 90th percentile by the nearest-rank method."""
    ordered = sorted(values)
    return ordered[max(math.ceil(0.9 * len(ordered)) - 1, 0)]


def format_table(results: Sequence[CaseResult]) -> str:
    lines: list[str] = []
    for klass in CLASSES:
        of_class = [result for result in results if result.klass == klass]
        rows = [
            Row("all", of_class),
            Row("holdout", [result for result in of_class if result.holdout]),
            Row("tune", [result for result in of_class if not result.holdout]),
        ]
        lines.append(f"Lớp {CLASS_TITLES[klass]}")
        lines.extend(_format_row(klass, row) for row in rows)
    if results:
        seconds = [result.latency_s for result in results]
        cost = sum(result.cost_usd_micros for result in results) / 1_000_000
        lines.append(
            f"latency: median {statistics.median(seconds):.2f} s, p90 {p90(seconds):.2f} s ({len(results)} cases)"
        )
        lines.append(f"cost: total {cost:.4f} USD, average {cost / len(results):.4f} USD per case")
    else:
        lines.append("no case was run")
    return "\n".join(lines)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eval_cases.py", description="Run assess on a manifest of cases and print the table of the 4 classes."
    )
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--split", choices=SPLITS, default="all")
    parser.add_argument("--class", dest="classes", default="", help="comma-separated classes, for example A,C")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--yes", action="store_true", help="confirm that real model calls (real money) may be made")
    return parser


def _count_by_class(cases: Sequence[EvalCase]) -> str:
    counts = Counter(case.klass for case in cases)
    return ", ".join(f"{klass} {counts.get(klass, 0)}" for klass in CLASSES)


def main(
    argv: Sequence[str] | None = None,
    *,
    build_runner: Callable[[Mapping[str, str]], LLMRunner] = build_llm_runner,
    env: Mapping[str, str] | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    stdout = out if out is not None else sys.stdout
    stderr = err if err is not None else sys.stderr
    environment = os.environ if env is None else env

    parser = _parser()
    try:
        # argparse prints its own message to the real stderr and raises SystemExit(2) on a bad command line.
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exit_:
        return 2 if exit_.code not in (0, None) else 0
    classes = [part.strip().upper() for part in args.classes.split(",") if part.strip()]
    unknown = [part for part in classes if part not in CLASSES]
    if unknown:
        print(f"error: unknown class {', '.join(unknown)}; use A, B, C or D", file=stderr)
        return 2
    if args.limit is not None and args.limit < 1:
        print("error: --limit must be at least 1", file=stderr)
        return 2

    try:
        all_cases = load_cases(args.manifest)
    except EvalDataError as error:
        for message in error.errors:
            print(f"error: {message}", file=stderr)
        print(f"{len(error.errors)} problem(s) in the manifest; no model was called", file=stderr)
        return 2

    for warning in holdout_warnings(all_cases):
        print(warning, file=stderr)
    cases = select_cases(all_cases, split=args.split, classes=classes, limit=args.limit)
    calls = sum(case.has_frames for case in cases)
    summary = (
        f"{len(cases)} cases ({_count_by_class(cases)}); at most {calls} model calls "
        f"(one per case with frames, retries not counted)"
    )
    if args.dry_run:
        print(f"dry run: {summary}", file=stdout)
        return 0
    if not args.yes:
        print(f"{summary}. A real run costs real money; add --yes to run it.", file=stderr)
        return 2
    if not cases:
        print("error: no case matches --split, --class and --limit", file=stderr)
        return 2

    out_handle: TextIO | None = None
    try:
        runner = build_runner(environment)
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            out_handle = args.out.open("w", encoding="utf-8")
        handle = out_handle

        def record(result: CaseResult) -> None:
            if handle is not None:
                handle.write(json.dumps(result.to_json(), ensure_ascii=False) + "\n")
                handle.flush()

        results = run_eval(runner, cases, on_result=record)
    except (LLMConfigError, OSError) as error:
        message = str(error)
        key = environment.get("TK_ANTHROPIC_API_KEY")
        if key:
            message = message.replace(key, "***")
        print(f"error: {message}", file=stderr)
        return 2
    except Exception as error:  # noqa: BLE001 - any other failure is exit 2, never the traceback exit 1
        print(f"error: unexpected {type(error).__name__}", file=stderr)
        return 2
    finally:
        if out_handle is not None:
            out_handle.close()
    print(format_table(results), file=stdout)
    failing = failing_classes(results)
    if failing:
        print(f"below threshold: {', '.join(failing)}", file=stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
