"""Summary of timing.csv from the export-eval workflow, for the slide numbers (rule A8).

Usage, from services/ai:
    uv run python ../../eval/tools/timing_summary.py ../../eval/data/a6-0312/timing.csv

Reads only timing.csv (no photo, no complaint text). p90 uses linear interpolation
(statistics.quantiles, method="inclusive"). Standard library only.
"""

from __future__ import annotations

import csv
import statistics
import sys
from collections import Counter
from pathlib import Path


def p90(values: list[float]) -> float:
    if len(values) < 2:
        return values[0]
    return statistics.quantiles(values, n=10, method="inclusive")[8]


def main(path: Path) -> None:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    timed = [r for r in rows if r["seconds_to_verdict"]]
    secs = [float(r["seconds_to_verdict"]) for r in timed]
    costs = [float(r["llm_cost_usd"]) for r in rows if r["llm_cost_usd"]]
    calls = [int(r["llm_calls"]) for r in rows if r["llm_calls"]]

    print(f"source: {path.name}")
    print(f"requests: {len(rows)} | status: {dict(Counter(r['status'] for r in rows))}")
    print(f"items per request: {dict(Counter(r['items'] for r in rows))}")
    print(
        f"seconds from the last frame to the verdict ({len(secs)} requests): "
        f"median {statistics.median(secs):.2f} s, p90 {p90(secs):.2f} s, max {max(secs):.2f} s"
    )
    slowest = sorted(timed, key=lambda r: float(r["seconds_to_verdict"]), reverse=True)[:3]
    print("slowest: " + ", ".join(f"{r['case_id']} {float(r['seconds_to_verdict']):.2f} s" for r in slowest))
    print(
        f"model cost per request: median {statistics.median(costs):.4f} USD, "
        f"max {max(costs):.4f} USD, total {sum(costs):.4f} USD"
    )
    print(f"model calls per request: median {statistics.median(calls):g}, total {sum(calls)}")
    print("label at capture time, by class (first letter of case_id):")
    for klass in sorted({r["case_id"][:1] for r in rows}):
        labels = Counter(r["label"] for r in rows if r["case_id"].startswith(klass))
        not_trusted = sum(n for label, n in labels.items() if label != "trusted")
        total = sum(labels.values())
        print(f"  {klass}: {dict(labels)} | not trusted {not_trusted}/{total}")
    print("note: class C rows here are the unedited capture, before any synthetic edit.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: timing_summary.py <timing.csv>")
    main(Path(sys.argv[1]))
