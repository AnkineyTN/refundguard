"""`scripts/export_eval.py` (A6b2): what it writes for one shop and a range of days, on moto.

The requests are made through the real buyer flow and the real pipeline with the fake AI client, so the rows the script
reads are the ones the API writes, and what it exports can be compared with what the AI function was sent.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest

from app import db
from app.ai_client import ASSESS, CHECK_BEAT, CLASSIFY, FakeAiClient
from app.config import get_settings
from app.schemas.contract_json import to_contract_json
from scripts import export_eval
from tests.contract_schema import schema_errors
from tests.eval_export.helpers import BUYER_EMAIL, BUYER_NAME, Stage, read_jsonl, read_timing
from tests.seller_helpers import EMAIL, FULL_NAME, OTHER_PHONE, PHONE

pytestmark = pytest.mark.usefixtures("_moto")

DAY = "2026-11-29"
COLUMNS = [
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
]


def export(stage: Stage, out: Path, *, first: str = DAY, last: str = DAY, shop_id: str | None = None) -> int:
    return export_eval.run(
        [
            "--stage",
            "test",
            "--shop-id",
            shop_id or stage.mine.shop_id,
            "--from",
            first,
            "--to",
            last,
            "--out",
            str(out),
        ]
    )


def frame_and_reference_keys(assess_input: dict[str, Any]) -> list[str]:
    keys = [*assess_input["reference_image_keys"], *assess_input["sibling_closeup_keys"]]
    for beat in assess_input["beats"]:
        for attempt in beat["attempts"]:
            keys.extend(attempt["frame_keys"])
    return list(dict.fromkeys(keys))


# ----------------------------------------------------------------------------------------------- cases.jsonl


def test_cases_are_the_photographed_items_of_the_right_shop_and_days(
    stage: Stage, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    out = tmp_path / "export"
    with caplog.at_level(logging.INFO, logger="export_eval"):
        assert export(stage, out) == 0
    cases = read_jsonl(out / "cases.jsonl")
    assert sorted(case["case_id"] for case in cases) == ["A03", "B04-i1", "B04-i2", "C12", "D07"]
    by_id = {case["case_id"]: case for case in cases}
    assert {case_id: (case["class"], case["holdout"]) for case_id, case in by_id.items()} == {
        "A03": ("A", True),
        "B04-i1": ("B", False),
        "B04-i2": ("B", False),
        "C12": ("C", True),
        "D07": ("D", False),
    }
    # only this shop, only these days: another shop's A05, an earlier day's A09, an order code that is no case (X99)
    wanted = {stage.started[code].request_id for code in ("A03", "B04", "C12", "D07")}
    assert {case["input"]["request_id"] for case in cases} == wanted
    text = (out / "cases.jsonl").read_text(encoding="utf-8")
    assert stage.other.shop_id not in text
    assert all(code not in text for code in ("A05", "A09", "X99"))
    assert any("skipped_order_code" in message and "X99" in message for message in caplog.messages)


def test_every_input_is_an_assess_input_with_the_strong_tier_and_a_file_for_every_key(
    stage: Stage, tmp_path: Path
) -> None:
    out = tmp_path / "export"
    assert export(stage, out) == 0
    for case in read_jsonl(out / "cases.jsonl"):
        where = case["case_id"]
        assert set(case) == {"case_id", "class", "holdout", "input", "files"}
        assert schema_errors("assess_input", case["input"]) == [], where
        assert case["input"]["tier"] == "strong"
        keys = frame_and_reference_keys(case["input"])
        assert keys and set(case["files"]) == set(keys), where  # the rule of eval_cases.py: a file for every key
        for key, path in case["files"].items():
            assert key.startswith(("frames/", "references/"))
            assert (out / key).is_file(), f"{where}: {key} was not exported"
            if case["class"] == "C" and key.startswith("frames/"):
                assert path == key[: -len(".jpg")] + "_synthetic.jpg"
                assert not (out / path).exists()  # a person puts the edited frame there
            else:
                assert path == key
        if case["class"] == "C":
            assert any("synthetic" in path for path in case["files"].values())  # the rule of eval_cases.py
        else:
            assert not any("synthetic" in path for path in case["files"].values())
        assert case["input"]["complaint_text"]  # AssessInput needs the complaint


def test_the_inputs_are_the_ones_the_ai_function_was_sent(stage: Stage, tmp_path: Path, fake_ai: FakeAiClient) -> None:
    out = tmp_path / "export"
    assert export(stage, out) == 0
    sent = {
        (request.input.request_id, request.input.item_id): to_contract_json(request.input)
        for request in fake_ai.requests[ASSESS]
    }
    cases = read_jsonl(out / "cases.jsonl")
    assert len(cases) == 5
    for case in cases:
        assert case["input"] == sent[(case["input"]["request_id"], case["input"]["item_id"])]


# ------------------------------------------------------------------------------------------------ beats.jsonl


def test_beats_are_the_attempts_that_have_frames_with_nothing_expected_yet(
    stage: Stage, tmp_path: Path, fake_ai: FakeAiClient
) -> None:
    out = tmp_path / "export"
    assert export(stage, out) == 0
    beats = read_jsonl(out / "beats.jsonl")
    assert len(beats) == 3 + 4 + 3 + 3  # A03, B04 (2 lines: 4 beats), C12, D07
    cases = {"A03", "B04", "C12", "D07"}
    sent = {
        (request.input.request_id, request.input.beat_index, request.input.attempt): to_contract_json(request.input)
        for request in fake_ai.requests[CHECK_BEAT]
    }
    for row in beats:
        assert set(row) == {
            "case_id",
            "beat_index",
            "attempt",
            "template_id",
            "input",
            "frames",
            "compare_frame",
            "expected_outcome",
        }
        assert row["case_id"] in cases
        assert row["expected_outcome"] is None
        assert row["template_id"] == row["input"]["template_id"] and row["template_id"]
        assert schema_errors("beat_check_input", row["input"]) == []
        assert row["frames"] == row["input"]["frame_keys"] and len(row["frames"]) == 3
        assert row["compare_frame"] == row["input"]["compare_frame_key"]
        for path in [*row["frames"], *([row["compare_frame"]] if row["compare_frame"] else [])]:
            assert (out / path).is_file()
        # the input is the one `check_beat` was sent
        assert row["input"] == sent[(row["input"]["request_id"], row["beat_index"], row["attempt"])]
    assert {row["template_id"] for row in beats} >= {"overview_fingers", "closeup_point", "rotate_view"}


def test_a_retake_gives_one_line_for_each_attempt(stage: Stage, tmp_path: Path) -> None:
    # make A03's first beat look like a retake: copy its attempt 1 as an attempt 2 with its own frames
    row = db.get_item("capture_sessions", {"request_id": stage.started["A03"].request_id})
    assert row is not None
    first = row["beats"][0]["attempts"][0]
    retake = dict(first) | {"attempt": 2}
    retake["frame_keys"] = [key.replace("-a1-", "-a2-") for key in first["frame_keys"]]
    row["beats"][0]["attempts"].append(retake)
    db.table("capture_sessions").put_item(Item=row)
    from tests.capture.helpers import put_frames

    put_frames(stage.started["A03"], 1, 2)
    out = tmp_path / "export"
    assert export(stage, out) == 0
    mine = [line for line in read_jsonl(out / "beats.jsonl") if line["case_id"] == "A03"]
    assert sorted((line["beat_index"], line["attempt"]) for line in mine) == [(1, 1), (1, 2), (2, 1), (3, 1)]


# ------------------------------------------------------------------------------------------------- timing.csv


def test_timing_has_a_line_for_every_request_with_seconds_and_cost(
    stage: Stage, tmp_path: Path, fake_ai: FakeAiClient
) -> None:
    out = tmp_path / "export"
    assert export(stage, out) == 0
    text = (out / "timing.csv").read_text(encoding="utf-8")
    assert text.splitlines()[0] == ",".join(COLUMNS)
    rows = {row["case_id"]: row for row in read_timing(out / "timing.csv")}
    # the cases and the two requests whose session is gone; not X99, not the other shop, not the earlier day
    assert set(rows) == {"A03", "B04", "C12", "D07", "A06", "D12"}
    costs = fake_ai.cost_micros
    first = rows["A03"]
    assert first["request_id"] == stage.started["A03"].request_id
    assert first["items"] == "1" and first["status"] == "ready" and first["label"] == "trusted"
    assert first["seconds_to_verdict"] == "7.500"
    assert first["last_frame_at"] < first["assessed_at"]
    assert first["llm_cost_usd"] == f"{(costs[CLASSIFY] + 3 * costs[CHECK_BEAT] + costs[ASSESS]) / 1_000_000:.6f}"
    assert first["llm_calls"] == "5"
    second = rows["B04"]
    assert second["items"] == "2"
    assert second["llm_cost_usd"] == f"{(costs[CLASSIFY] + 4 * costs[CHECK_BEAT] + 2 * costs[ASSESS]) / 1_000_000:.6f}"
    assert second["llm_calls"] == str(1 + 4 + 2)
    assert rows["A06"]["seconds_to_verdict"] == "0.000"  # a frozen clock between the last frame and the verdict


def test_an_older_request_without_cost_attributes_counts_as_zero(stage: Stage, tmp_path: Path) -> None:
    key = {"shop_id": stage.mine.shop_id, "request_id": stage.started["D07"].request_id}
    db.table("requests").update_item(Key=key, UpdateExpression="REMOVE llm_cost_micros, llm_calls")
    out = tmp_path / "export"
    assert export(stage, out) == 0
    row = next(row for row in read_timing(out / "timing.csv") if row["case_id"] == "D07")
    assert (row["llm_cost_usd"], row["llm_calls"]) == ("0.000000", "0")


# ------------------------------------------------------------------------------------- limits of the source


def test_a_request_whose_session_is_gone_gets_no_case_and_no_beat_but_is_listed(
    stage: Stage, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    out = tmp_path / "export"
    with caplog.at_level(logging.INFO, logger="export_eval"):
        assert export(stage, out) == 0
    gone = {stage.started["A06"].request_id, stage.started["D12"].request_id}  # a deleted row, a `ttl` in the past
    assert gone.isdisjoint(case["input"]["request_id"] for case in read_jsonl(out / "cases.jsonl"))
    assert gone.isdisjoint(row["input"]["request_id"] for row in read_jsonl(out / "beats.jsonl"))
    for request_id in gone:
        assert any(m.startswith("skipped_session_expired") and request_id in m for m in caplog.messages)


def test_a_request_whose_frames_were_deleted_is_left_out_of_cases_and_beats(
    stage: Stage, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    request_id = stage.started["B04"].request_id
    db.table("capture_sessions").update_item(
        Key={"request_id": request_id},
        UpdateExpression="SET frames_deleted = :yes",
        ExpressionAttributeValues={":yes": True},
    )
    out = tmp_path / "export"
    with caplog.at_level(logging.INFO, logger="export_eval"):
        assert export(stage, out) == 0
    assert not any(case["case_id"].startswith("B04") for case in read_jsonl(out / "cases.jsonl"))
    assert any(m.startswith("skipped_frames_deleted") and request_id in m for m in caplog.messages)
    assert any(row["case_id"] == "B04" for row in read_timing(out / "timing.csv"))


def test_a_frame_missing_from_s3_leaves_that_request_out_and_the_rest_in(
    stage: Stage, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    import boto3

    request_id = stage.started["C12"].request_id
    key = f"frames/{stage.mine.shop_id}/{request_id}/b1-a1-f0.jpg"
    boto3.client("s3", region_name=get_settings().aws_region).delete_object(Bucket=get_settings().media_bucket, Key=key)
    out = tmp_path / "export"
    with caplog.at_level(logging.INFO, logger="export_eval"):
        assert export(stage, out) == 0
    assert sorted(case["case_id"] for case in read_jsonl(out / "cases.jsonl")) == ["A03", "B04-i1", "B04-i2", "D07"]
    assert all(row["case_id"] != "C12" for row in read_jsonl(out / "beats.jsonl"))
    assert any(m.startswith("skipped_download_failed") and request_id in m for m in caplog.messages)


def test_the_range_of_days_decides_which_requests_are_read(stage: Stage, tmp_path: Path) -> None:
    earlier = tmp_path / "earlier"
    assert export(stage, earlier, first="2026-11-27", last="2026-11-27") == 0
    assert [row["case_id"] for row in read_timing(earlier / "timing.csv")] == ["A09"]  # its session expired a day ago
    assert read_jsonl(earlier / "cases.jsonl") == []
    both = tmp_path / "both"
    assert export(stage, both, first="2026-11-27", last="2026-11-29") == 0
    assert {row["case_id"] for row in read_timing(both / "timing.csv")} == {
        "A09",
        "A03",
        "B04",
        "C12",
        "D07",
        "A06",
        "D12",
    }
    none = tmp_path / "none"
    assert export(stage, none, first="2026-11-30", last="2026-12-02") == 0
    assert read_timing(none / "timing.csv") == [] and (none / "cases.jsonl").read_text(encoding="utf-8") == ""


def test_another_shop_is_exported_on_its_own(stage: Stage, tmp_path: Path) -> None:
    out = tmp_path / "export"
    assert export(stage, out, shop_id=stage.other.shop_id) == 0
    assert [case["case_id"] for case in read_jsonl(out / "cases.jsonl")] == ["A05"]
    assert not (out / "frames" / stage.mine.shop_id).exists()


# ------------------------------------------------------------------------------------------------- privacy


def test_no_file_holds_a_name_an_email_or_a_phone_number(stage: Stage, tmp_path: Path) -> None:
    out = tmp_path / "export"
    assert export(stage, out) == 0
    secrets = [BUYER_NAME, BUYER_EMAIL, "minh.tran", PHONE, OTHER_PHONE, EMAIL, FULL_NAME, "0912345678"]
    checked = 0
    for path in out.rglob("*"):
        if path.is_file() and path.suffix in {".jsonl", ".csv"}:
            text = path.read_text(encoding="utf-8")
            checked += 1
            assert not any(secret in text for secret in secrets), path.name
    assert checked == 3
    assert not any(path.suffix not in {".jsonl", ".csv", ".jpg"} for path in out.rglob("*") if path.is_file())


def test_the_log_and_the_summary_hold_no_name_or_email(
    stage: Stage, tmp_path: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    with caplog.at_level(logging.DEBUG, logger="export_eval"):
        assert export(stage, tmp_path / "export") == 0
    printed = capsys.readouterr()
    everything = "\n".join(caplog.messages) + printed.out + printed.err
    assert "requests=6 items=5 attempts=13" in printed.out
    assert not any(secret in everything for secret in (BUYER_NAME, BUYER_EMAIL, "minh.tran", PHONE))
    assert "Sản phẩm" not in everything  # the complaint text


# ----------------------------------------------------------------------------------------- the command line


def test_a_folder_that_is_not_empty_is_refused(
    stage: Stage, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "old.txt").write_text("x", encoding="utf-8")
    assert export(stage, tmp_path) == 1
    assert "empty" in capsys.readouterr().err
    assert sorted(path.name for path in tmp_path.iterdir()) == ["old.txt"]


@pytest.mark.parametrize(
    "changes",
    [
        ["--stage", "prod"],  # TABLE_PREFIX is tk-test-: another stage's tables are never read
        ["--shop-id", "not-a-shop"],
        ["--from", "2026-13-01"],
        ["--from", "2026-12-01"],  # after --to
        ["--stage", "Prod Stage"],
    ],
)
def test_wrong_arguments_stop_before_anything_is_read_or_written(
    stage: Stage, tmp_path: Path, changes: list[str]
) -> None:
    arguments = {
        "--stage": "test",
        "--shop-id": stage.mine.shop_id,
        "--from": DAY,
        "--to": DAY,
        "--out": str(tmp_path / "export"),
    }
    arguments[changes[0]] = changes[1]
    argv = [part for pair in arguments.items() for part in pair]
    assert export_eval.run(argv) == 1
    assert not (tmp_path / "export").exists()


# ---------------------------------------------------------------------------------------------- pure parts


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("A03", ("A", True)),
        ("A04", ("A", False)),
        ("B04", ("B", False)),
        ("C12", ("C", True)),
        ("D07", ("D", False)),
        ("A0", ("A", True)),
        ("X99", None),
        ("E01", None),
        ("a03", None),
        ("A", None),
        ("A-03", None),
        ("DH-7K2Q9M", None),
        ("A03 ", None),
        ("", None),
    ],
)
def test_the_order_code_decides_class_and_holdout(code: str, expected: tuple[str, bool] | None) -> None:
    assert export_eval.case_parts(code) == expected


def test_synthetic_paths_and_seconds() -> None:
    assert export_eval.synthetic_path("frames/s/r/b1-a1-f0.jpg") == "frames/s/r/b1-a1-f0_synthetic.jpg"
    assert export_eval.seconds_between("2026-11-29T08:00:00.000Z", "2026-11-29T08:00:07.500Z") == 7.5
    assert export_eval.seconds_between(None, "2026-11-29T08:00:07.500Z") is None
    assert export_eval.seconds_between("bad", "2026-11-29T08:00:07.500Z") is None
    capture: list[dict[str, Any]] = [
        {"attempts": [{"completed_at": "2026-11-29T08:00:05.000Z", "frames": [{"frame_index": 0}]}]},
        {"attempts": [{"completed_at": "2026-11-29T08:00:30.000Z", "frames": []}]},  # `late`: no frames
    ]
    assert export_eval.last_frame_at(capture) == "2026-11-29T08:00:05.000Z"
    assert export_eval.last_frame_at(capture[1:]) == "2026-11-29T08:00:30.000Z"  # frames deleted: any attempt
    assert export_eval.last_frame_at([]) is None
