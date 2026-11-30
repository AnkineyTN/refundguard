"""Manual evaluation of the check_beat step against the real model (docs/plan.md section 8, task A3).

It reads a manifest in JSON Lines that a person prepares. One line is one attempt:

    {"input": {<BeatCheckInput>}, "frames": ["a.jpg", "b.jpg", "c.jpg"], "compare_frame": "x.jpg" | null,
     "expected_outcome": "pass" | "fail" | "unclear"}

``frames`` lists the files of ``input.frame_keys``, in the same order; ``compare_frame`` is the file of
``input.compare_frame_key`` (omit or null when that key is null). Relative paths are read from the folder of the
manifest. It runs ``check_beat(...)`` with the real model and prints:

- how many attempts get the expected outcome (goal: at least 90% of 60 frames, deliberate wrong ones included);
- the median time of a call (goal: under 3 seconds);
- tokens and cost.

    uv run --env-file .env python scripts/eval_check_beat.py <manifest.jsonl>

Run it from ``services/ai``. EVERY RUN COSTS REAL MONEY (one call to the fast model per line). pytest and CI never run
this script against the real API: the tests call ``run_eval`` with a fake runner.

Exit codes: 0 the evaluation ran; 2 missing configuration, unreadable data or bad arguments.
The API key is never printed.
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

# The script lives in scripts/, so put the service root (the parent of scripts/) on the import path.
_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(_SERVICE_ROOT))

from pydantic import ValidationError

from app.check_beat import BeatCheckError, FrameReader, check_beat
from app.llm.errors import LLMConfigError
from app.llm.factory import build_llm_runner
from app.llm.runner import LLMRunner
from app.schemas.generated import BeatCheckInput, BeatCheckOutcome, BeatCheckResult, LlmUsage

TARGET_CORRECT_PCT = 90.0
TARGET_MEDIAN_S = 3.0


class EvalDataError(Exception):
    """The manifest or a file it names is missing or has a line that does not fit the format. Exit code 2."""


@dataclass(frozen=True)
class EvalCase:
    name: str
    beat_input: BeatCheckInput
    expected_outcome: BeatCheckOutcome
    files: Mapping[str, Path]
    """S3 key of every frame of the case (and of the compare frame) -> file on disk."""


class FileFrameReader:
    """A ``FrameReader`` over the files of one case."""

    def __init__(self, files: Mapping[str, Path]) -> None:
        self._files = files

    def read(self, s3_key: str) -> bytes:
        path = self._files[s3_key]
        return path.read_bytes()


@dataclass
class EvalReport:
    total: int = 0
    correct: int = 0
    errors: int = 0
    seconds: list[float] = field(default_factory=list)
    usages: list[LlmUsage] = field(default_factory=list)
    wrong: list[str] = field(default_factory=list)

    @property
    def correct_pct(self) -> float:
        return 100.0 * self.correct / self.total if self.total else 0.0

    @property
    def median_s(self) -> float | None:
        return statistics.median(self.seconds) if self.seconds else None

    @property
    def input_tokens(self) -> int:
        return sum(usage.input_tokens for usage in self.usages)

    @property
    def output_tokens(self) -> int:
        return sum(usage.output_tokens for usage in self.usages)

    @property
    def cost_usd(self) -> float:
        return sum(usage.cost_usd_micros for usage in self.usages) / 1_000_000


def load_cases(manifest: Path) -> list[EvalCase]:
    """Read the manifest. Raises ``EvalDataError`` for a missing file or a line that does not fit."""
    try:
        lines = manifest.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise EvalDataError(f"cannot read {manifest.name}: {error.strerror or error}") from error
    cases: list[EvalCase] = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        where = f"{manifest.name} line {number}"
        try:
            row = json.loads(line)
            beat_input = BeatCheckInput.model_validate(row["input"])
            expected = BeatCheckOutcome(row["expected_outcome"])
            frames = row["frames"]
            compare = row.get("compare_frame")
        except (ValueError, KeyError, TypeError, ValidationError) as error:
            raise EvalDataError(f"{where} does not fit the format: {type(error).__name__}") from error
        if not isinstance(frames, list) or len(frames) != len(beat_input.frame_keys):
            raise EvalDataError(f"{where}: frames must list one file per input.frame_keys")
        if (compare is None) != (beat_input.compare_frame_key is None):
            raise EvalDataError(f"{where}: compare_frame and input.compare_frame_key must both be set or both null")
        files = {key: manifest.parent / str(path) for key, path in zip(beat_input.frame_keys, frames, strict=True)}
        if beat_input.compare_frame_key is not None:
            files[beat_input.compare_frame_key] = manifest.parent / str(compare)
        missing = [path.name for path in files.values() if not path.is_file()]
        if missing:
            raise EvalDataError(f"{where}: missing file {missing[0]}")
        cases.append(EvalCase(f"line {number}", beat_input, expected, files))
    if not cases:
        raise EvalDataError(f"{manifest.name} has no case")
    return cases


def run_eval(
    runner: LLMRunner,
    cases: Sequence[EvalCase],
    *,
    reader_for: Callable[[EvalCase], FrameReader] = lambda case: FileFrameReader(case.files),
    clock: Callable[[], float] = time.perf_counter,
) -> EvalReport:
    """Run every case through ``check_beat`` and count the results. ``reader_for`` and ``clock`` are for tests."""
    report = EvalReport()
    for case in cases:
        report.total += 1
        started = clock()
        try:
            result: BeatCheckResult = check_beat(case.beat_input, runner, images=reader_for(case))
        except BeatCheckError as error:
            report.seconds.append(clock() - started)
            report.usages.extend(error.usages)
            report.errors += 1
            report.wrong.append(f"{case.name}: error {error.code.value}")
            continue
        report.seconds.append(clock() - started)
        report.usages.extend(result.llm_usage)
        if result.outcome is case.expected_outcome:
            report.correct += 1
        else:
            hint = result.hint_code.value if result.hint_code else "none"
            report.wrong.append(
                f"{case.name} ({case.beat_input.role.value}): expected {case.expected_outcome.value}, "
                f"got {result.outcome.value} (hint {hint})"
            )
    return report


def format_report(report: EvalReport) -> str:
    median = report.median_s
    lines = [
        (
            f"attempts with the expected outcome: {report.correct}/{report.total} ({report.correct_pct:.1f}%) "
            f"(goal: at least {TARGET_CORRECT_PCT:.0f}%)"
        ),
        f"calls that raised an error: {report.errors}",
        (
            f"median time of a call: {median:.2f} s (goal: under {TARGET_MEDIAN_S:.0f} s)"
            if median is not None
            else "median time of a call: none"
        ),
        (
            f"tokens: {report.input_tokens} in, {report.output_tokens} out; cost: {report.cost_usd:.4f} USD "
            f"({len(report.usages)} model calls)"
        ),
    ]
    lines.extend(f"  wrong: {entry}" for entry in report.wrong)
    return "\n".join(lines)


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
    if argv is None or len(argv) != 1:
        print("usage: eval_check_beat.py <manifest.jsonl>", file=stderr)
        return 2
    try:
        cases = load_cases(Path(argv[0]))
        runner = build_runner(environment)
        report = run_eval(runner, cases)
    except (EvalDataError, LLMConfigError, OSError) as error:
        message = str(error)
        key = environment.get("TK_ANTHROPIC_API_KEY")
        if key:
            message = message.replace(key, "***")
        print(f"error: {message}", file=stderr)
        return 2
    print(format_report(report), file=stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
