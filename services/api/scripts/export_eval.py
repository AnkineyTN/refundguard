"""Export the data of a capture session on a deployed stage, to run the evaluation scripts of `services/ai` (task A6b2).

Run it from `services/api` (the workflow `.github/workflows/export-eval.yml` does; a laptop has no AWS keys):

    uv run python scripts/export_eval.py --stage prod --shop-id k7m4q2xa --from 2026-12-01 --to 2026-12-01 --out ./export

The configuration comes from the environment like `seed_demo.py` (`TABLE_PREFIX`, `MEDIA_BUCKET`, `AWS_REGION`, ...).
`TABLE_PREFIX` must be `tk-<stage>-`, so a wrong `--stage` cannot read the tables of another one.

It reads the requests of one shop whose `created_at` (UTC day) is in the range and writes, under `--out`:

- `frames/...` and `references/...` (and `samples/...`): the photos the cases use, each under its own S3 key;
- `cases.jsonl`: one line per photographed item (group (a) or (b)) in the format of `services/ai/scripts/eval_cases.py`.
  `input` is the `AssessInput` that `app.pipeline.build_request` builds, `tier: strong`. `case_id` is the order code
  (`A07`; `A07-i2` when the request has several lines), `class` its first letter, `holdout` is true when its number
  is a multiple of 3. For class C every frame path ends in `_synthetic.jpg`: a person puts the edited photo there;
- `beats.jsonl`: one line per beat attempt that has frames, in the format of `scripts/eval_check_beat.py`, with
  `expected_outcome: null` to be filled by a person, plus `case_id`, `beat_index`, `attempt` and `template_id`;
- `timing.csv`: one line per request: the time from the last frame to the verdict, and what the model calls cost.

An order code that is not a letter A-D followed by digits is skipped (and listed in the log). A request whose capture
session is gone (`capture_sessions` expires one day after `expires_at`) gets a `timing.csv` line only: its cases and
beats cannot be rebuilt, so export within a day of the capture. The buyer's name and email and the seller's phone are
never read. The complaint text is written, because `AssessInput` needs it.

Exit codes: 0 done; 1 bad arguments, bad configuration or an `--out` folder that is not empty.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

# The script lives in scripts/, so put the service root (the parent of scripts/) on the import path.
_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(_SERVICE_ROOT))

from botocore.exceptions import BotoCoreError, ClientError

from app import capture_session, clock, db, ids, media, pipeline, products
from app.config import get_settings
from app.schemas.contract_json import to_contract_json
from app.schemas.generated import LlmTier

logger = logging.getLogger("export_eval")

CASE_CODE = re.compile(r"^[A-D][0-9]+$")
SYNTHETIC_SUFFIX = "_synthetic.jpg"
STAGE = re.compile(r"^[a-z][a-z0-9-]{0,19}$")
SAFE_KEY = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]*$")
REQUEST_ATTRIBUTES = (  # no buyer_name, buyer_email or client_ip_hash: the export has no use for them
    "request_id",
    "order_code",
    "items",
    "status",
    "label",
    "created_at",
    "assessed_at",
    "capture",
    "llm_cost_micros",
    "llm_calls",
)
TIMING_COLUMNS = (
    "case_id",
    "request_id",
    "items",
    "last_frame_at",
    "assessed_at",
    "seconds_to_verdict",
    "llm_cost_usd",
    "llm_calls",
    "status",
    "label",
)


class ExportError(Exception):
    """The arguments, the configuration or the output folder are wrong. The message holds no personal data."""


@dataclass(slots=True)
class Totals:
    """What the run did; `summary()` is the text for the workflow summary. It holds no content of a request."""

    requests: int = 0
    items: int = 0
    attempts: int = 0
    skipped_pattern: int = 0
    skipped_no_session: int = 0
    skipped_other: int = 0
    files: int = 0

    def summary(self) -> str:
        return (
            f"requests={self.requests} items={self.items} attempts={self.attempts} files={self.files} "
            f"skipped: order_code_not_a_case={self.skipped_pattern} session_expired={self.skipped_no_session} "
            f"other={self.skipped_other}"
        )


@dataclass(slots=True)
class _Pieces:
    """What one request adds to the output, kept apart until its files are downloaded."""

    cases: list[dict[str, Any]] = field(default_factory=list)
    beats: list[dict[str, Any]] = field(default_factory=list)
    keys: set[str] = field(default_factory=set)


# ------------------------------------------------------------------------------------------------ pure parts


def parse_day(text: str, name: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ExportError(f"{name} must be a date like 2026-12-01") from None


def case_parts(order_code: str) -> tuple[str, bool] | None:
    """`(class, holdout)` of an order code such as `C12`, or None when it is not one (`X99`, `DH-7K2Q9M`)."""
    if not CASE_CODE.fullmatch(order_code):
        return None
    return order_code[0], int(order_code[1:]) % 3 == 0


def synthetic_path(key: str) -> str:
    """`frames/s/r/b1-a1-f0.jpg` -> `frames/s/r/b1-a1-f0_synthetic.jpg`: where a person puts the edited frame."""
    return f"{key[:-4]}{SYNTHETIC_SUFFIX}" if key.endswith(".jpg") else f"{key}{SYNTHETIC_SUFFIX}"


def _is_frame(key: str) -> bool:
    return key.startswith("frames/")


def last_frame_at(capture: Sequence[Mapping[str, Any]]) -> str | None:
    """When the buyer's last attempt with frames ended, read from `requests.capture` (it stays after the session goes).

    After "Xóa ngay" the summaries have no frames, so the last attempt of any kind is used instead.
    """
    with_frames: list[str] = []
    anything: list[str] = []
    for beat in capture:
        for attempt in beat.get("attempts", []):
            stamp = attempt.get("completed_at")
            if not stamp:
                continue
            anything.append(str(stamp))
            if attempt.get("frames"):
                with_frames.append(str(stamp))
    chosen = with_frames or anything
    return max(chosen) if chosen else None


def seconds_between(start: str | None, end: str | None) -> float | None:
    if not start or not end:
        return None
    try:
        return round((datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds(), 3)
    except ValueError:
        return None


def timing_row(case_id: str, row: Mapping[str, Any]) -> dict[str, Any]:
    last = last_frame_at(row.get("capture") or [])
    assessed = row.get("assessed_at")
    seconds = seconds_between(last, assessed)
    micros = int(row.get("llm_cost_micros") or 0)
    return {
        "case_id": case_id,
        "request_id": row["request_id"],
        "items": len(row["items"]),
        "last_frame_at": last or "",
        "assessed_at": assessed or "",
        "seconds_to_verdict": "" if seconds is None else f"{seconds:.3f}",
        "llm_cost_usd": f"{micros / 1_000_000:.6f}",
        "llm_calls": int(row.get("llm_calls") or 0),
        "status": row.get("status") or "",
        "label": row.get("label") or "",
    }


# ------------------------------------------------------------------------------------------------ one request


def _case_lines(
    row: Mapping[str, Any],
    session: Mapping[str, Any],
    case_id: str,
    klass: str,
    holdout: bool,
    references: Mapping[str, list[str]],
) -> tuple[list[dict[str, Any]], set[str]]:
    lines: list[dict[str, Any]] = []
    keys: set[str] = set()
    several = len(row["items"]) > 1
    for unit in session["units"]:
        line = next((item for item in row["items"] if item["item_id"] == unit["item_id"]), None)
        if line is None:
            logger.warning("unit_not_in_request request_id=%s item_id=%s", row["request_id"], unit["item_id"])
            continue
        try:
            built = pipeline.build_request(row, session, unit, references.get(line["product_id"], []), LlmTier.strong)
        except pipeline._UnitError as error:
            logger.warning(
                "assess_input_failed request_id=%s item_id=%s reason=%s", row["request_id"], unit["item_id"], error
            )
            continue
        assess_input = built.input
        used = list(
            dict.fromkeys(
                [
                    *assess_input.reference_image_keys,
                    *assess_input.sibling_closeup_keys,
                    *(key for beat in assess_input.beats for attempt in beat.attempts for key in attempt.frame_keys),
                ]
            )
        )
        keys.update(used)
        edited = klass == "C"
        lines.append(
            {
                "case_id": f"{case_id}-{unit['item_id']}" if several else case_id,
                "class": klass,
                "holdout": holdout,
                "input": to_contract_json(assess_input),
                "files": {key: synthetic_path(key) if edited and _is_frame(key) else key for key in used},
            }
        )
    return lines, keys


def _beat_lines(session: Mapping[str, Any], request_id: str, case_id: str) -> tuple[list[dict[str, Any]], set[str]]:
    lines: list[dict[str, Any]] = []
    keys: set[str] = set()
    for beat in session["beats"]:
        for attempt in beat["attempts"]:
            if not attempt.get("frame_keys"):
                continue  # `late`: no frames were checked
            check_input = capture_session.build_check_input(
                dict(session), beat, attempt, list(attempt["frame_keys"]), request_id
            )
            used = [
                *check_input.frame_keys,
                *([check_input.compare_frame_key] if check_input.compare_frame_key else []),
            ]
            keys.update(used)
            lines.append(
                {
                    "case_id": case_id,
                    "beat_index": beat["index"],
                    "attempt": attempt["attempt"],
                    "template_id": check_input.template_id,
                    "input": to_contract_json(check_input),
                    "frames": list(check_input.frame_keys),
                    "compare_frame": check_input.compare_frame_key,
                    "expected_outcome": None,
                }
            )
    return lines, keys


def _usable_session(request_id: str, shop_id: str) -> dict[str, Any] | None:
    """The capture session of a request, or None when it is gone (past its TTL) or holds no frames any more."""
    session = db.get_item("capture_sessions", {"request_id": request_id})
    if session is None or session.get("shop_id") != shop_id:
        return None
    if int(session.get("ttl", 0)) <= clock.epoch_s():
        return None
    return session


def _download(keys: set[str], out: Path) -> int:
    """Write every key under `out`, at the same relative path. Raises `OSError`, `ClientError`, `BotoCoreError`."""
    settings = get_settings()
    client = media._client(settings.aws_region)
    for key in sorted(keys):
        if not SAFE_KEY.fullmatch(key) or ".." in key.split("/"):
            raise OSError("unsafe key")
        target = out / key
        if target.is_file():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        body = client.get_object(Bucket=settings.media_bucket, Key=key)["Body"].read()
        target.write_bytes(body)
    return len(keys)


# ------------------------------------------------------------------------------------------------ the run


def export(shop_id: str, first: date, last: date, out: Path) -> Totals:
    """Write the export of `shop_id` for the UTC days `first` to `last` (both included) into `out`."""
    begin = datetime(first.year, first.month, first.day, tzinfo=UTC)
    end = datetime(last.year, last.month, last.day, tzinfo=UTC) + timedelta(days=1)
    begin_s, end_s = clock.iso_utc(begin), clock.iso_utc(end)
    rows = [
        row
        for row in db.query_by_shop("requests", shop_id, attributes=REQUEST_ATTRIBUTES)
        if begin_s <= str(row.get("created_at", "")) < end_s
    ]
    totals = Totals()
    cases: list[dict[str, Any]] = []
    beats: list[dict[str, Any]] = []
    timing: list[dict[str, Any]] = []
    used_ids: dict[str, int] = {}
    reference_cache: dict[str, list[str]] = {}
    for row in sorted(rows, key=lambda item: str(item["request_id"])):
        request_id = row["request_id"]
        order_code = str(row.get("order_code", ""))
        parts = case_parts(order_code)
        if parts is None:
            totals.skipped_pattern += 1
            logger.warning(
                "skipped_order_code request_id=%s order_code=%s reason=not_a_case_code", request_id, order_code
            )
            continue
        klass, holdout = parts
        used_ids[order_code] = used_ids.get(order_code, 0) + 1
        case_id = order_code if used_ids[order_code] == 1 else f"{order_code}-r{used_ids[order_code]}"
        if used_ids[order_code] > 1:
            logger.warning("repeated_order_code request_id=%s case_id=%s", request_id, case_id)

        pieces = _Pieces()
        session = _usable_session(request_id, shop_id)
        if session is None:
            totals.skipped_no_session += 1
            logger.warning("skipped_session_expired request_id=%s case_id=%s", request_id, case_id)
        elif session.get("frames_deleted"):
            totals.skipped_other += 1
            logger.warning("skipped_frames_deleted request_id=%s case_id=%s", request_id, case_id)
            session = None
        if session is not None:
            wanted = {line["product_id"] for line in row["items"]} - set(reference_cache)
            if wanted:
                found = products.get_many(shop_id, wanted)
                for product_id in wanted:
                    reference_cache[product_id] = list(found.get(product_id, {}).get("image_keys", []))
            pieces.cases, case_keys = _case_lines(row, session, case_id, klass, holdout, reference_cache)
            pieces.beats, beat_keys = _beat_lines(session, request_id, case_id)
            pieces.keys = case_keys | beat_keys
            try:
                totals.files += _download(pieces.keys, out)
            except (OSError, ClientError, BotoCoreError) as error:
                totals.skipped_other += 1
                logger.warning(
                    "skipped_download_failed request_id=%s case_id=%s type=%s",
                    request_id,
                    case_id,
                    type(error).__name__,
                )
                pieces = _Pieces()
        cases.extend(pieces.cases)
        beats.extend(pieces.beats)
        timing.append(timing_row(case_id, row))
        totals.requests += 1
        totals.items += len(pieces.cases)
        totals.attempts += len(pieces.beats)

    _write_jsonl(out / "cases.jsonl", cases)
    _write_jsonl(out / "beats.jsonl", beats)
    with (out / "timing.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=TIMING_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(timing)
    return totals


def _write_jsonl(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def run(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export evaluation data of one shop from a deployed stage.")
    parser.add_argument("--stage", required=True, help="stage name, for example prod or dev")
    parser.add_argument("--shop-id", required=True)
    parser.add_argument("--from", dest="first", required=True, help="first UTC day, YYYY-MM-DD")
    parser.add_argument("--to", dest="last", required=True, help="last UTC day, YYYY-MM-DD")
    parser.add_argument("--out", required=True, help="folder to write; must be empty or not exist")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    try:
        if not STAGE.fullmatch(args.stage):
            raise ExportError("--stage must be a short lowercase name such as prod")
        if not ids.is_shop_id(args.shop_id):
            raise ExportError("--shop-id is not a shop id")
        first, last = parse_day(args.first, "--from"), parse_day(args.last, "--to")
        if last < first:
            raise ExportError("--to must not be before --from")
        if get_settings().table_prefix != f"tk-{args.stage}-":
            raise ExportError(f"TABLE_PREFIX must be tk-{args.stage}- for --stage {args.stage}")
        out = Path(args.out)
        if out.exists() and (not out.is_dir() or any(out.iterdir())):
            raise ExportError("--out must be an empty folder or not exist")
        out.mkdir(parents=True, exist_ok=True)
        totals = export(args.shop_id, first, last, out)
    except ExportError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(totals.summary())
    return 0


if __name__ == "__main__":
    sys.exit(run())
