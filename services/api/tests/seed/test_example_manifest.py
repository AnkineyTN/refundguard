"""`infra/seed/requests.example.jsonl` is what a judge opens: it must be real UTF-8 Vietnamese and agree with itself."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from typing import Any

import pytest

from tests.seed.helpers import EXAMPLE_MANIFEST, REPO_ROOT

# A question mark between two letters is what a lost accent leaves behind ("C?c b? m?").
LOST_ACCENT = re.compile(r"[^\W\d_]\?[^\W\d_]")

# docs/contracts/ai.md section 6 (`scoring-v6`), as in services/ai/app/assess/scoring.py. services/api does not import
# services/ai, so the numbers are written again here. Change both together with `scoring_version`.
WEIGHTS_PCT = {
    "challenge_compliance": 25,
    "same_object": 15,
    "damage_consistency": 15,
    "reference_match": 15,
    "claim_match": 20,
    "capture_integrity": 10,
}
POINTS_PCT = {"pass": 100, "unclear": 50, "fail": 0}  # `not_applicable` leaves the score
BLOCKS_TRUSTED = {"challenge_failed", "virtual_camera", "screen_detected", "duplicate_unit"}


def _lines() -> list[dict[str, Any]]:
    text = EXAMPLE_MANIFEST.read_bytes().decode("utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _strings(node: Any, name: str = "") -> Iterator[tuple[str, str]]:
    """Every (key, text) of the user-facing strings: `*_vi`, `complaint_text` and the reply drafts."""
    if isinstance(node, Mapping):
        for key, value in node.items():
            if key == "reply_drafts" and isinstance(value, Mapping):
                for draft_key, draft in value.items():
                    yield f"reply_drafts.{draft_key}", str(draft)
            else:
                yield from _strings(value, str(key))
    elif isinstance(node, list):
        for value in node:
            yield from _strings(value, name)
    elif isinstance(node, str) and (name.endswith("_vi") or name == "complaint_text"):
        yield name, node


def trust_score(statuses: Mapping[str, str]) -> int:
    earned = counted = 0
    for key, status in statuses.items():
        points = POINTS_PCT.get(status)
        if points is None:
            continue
        earned += WEIGHTS_PCT[key] * points
        counted += WEIGHTS_PCT[key]
    return 0 if counted == 0 else (2 * earned + counted) // (2 * counted)


def label(
    score: int,
    statuses: Mapping[str, str],
    hard_rules: set[str],
    *,
    wrong_item: bool,
    after_extra: bool = False,
    screen_by_both: bool = False,
) -> str:
    """The label rules of ai.md section 6 (`scoring-v6`), in order, as `decide_label` in services/ai.

    The example verdicts all have frames and belong to group (a) or (b), so `claim_match` must pass for `trusted`.
    None of them has an extra beat or a screen seen by both checks, so the two flags stay false for them.
    """
    if "virtual_camera" in hard_rules:
        return "suspected_fake"
    if score < 45:
        return "suspected_fake"
    claim = statuses.get("claim_match")
    if claim == "fail" and after_extra and "challenge_failed" not in hard_rules:
        return "suspected_fake"
    if screen_by_both:
        return "suspected_fake"
    if hard_rules & BLOCKS_TRUSTED or "fail" in statuses.values() or score < 80:
        return "need_more_evidence"
    if wrong_item and statuses["reference_match"] != "pass":
        return "need_more_evidence"
    if claim != "pass":
        return "need_more_evidence"
    return "trusted"


def _constant(relative: str, name: str) -> str:
    source = (REPO_ROOT / relative).read_text(encoding="utf-8")
    found = re.search(rf'^{name}\s*=\s*"([^"]+)"', source, re.MULTILINE)
    if found is None:
        pytest.fail(f"{name} not found in {relative}")
    return found.group(1)


ALL_PASS = {key: "pass" for key in WEIGHTS_PCT}


@pytest.mark.parametrize(
    ("statuses", "hard_rules", "after_extra", "screen_by_both", "expected"),
    [
        (ALL_PASS, set(), False, False, "trusted"),
        # F8: four passing signals prove a real object filmed live, not the claim.
        ({**ALL_PASS, "claim_match": "unclear"}, set(), False, False, "need_more_evidence"),
        # F11: a failed claim asks for the extra beat first, and is a fake only after it.
        ({**ALL_PASS, "claim_match": "fail"}, set(), False, False, "need_more_evidence"),
        ({**ALL_PASS, "claim_match": "fail"}, set(), True, False, "suspected_fake"),
        ({**ALL_PASS, "claim_match": "fail"}, {"challenge_failed"}, True, False, "need_more_evidence"),
        # F12: a screen seen by both checks.
        (ALL_PASS, set(), False, True, "suspected_fake"),
    ],
)
def test_the_copied_label_rules_are_those_of_scoring_v6(
    statuses: dict[str, str], hard_rules: set[str], after_extra: bool, screen_by_both: bool, expected: str
) -> None:
    score = trust_score(statuses)
    found = label(score, statuses, hard_rules, wrong_item=False, after_extra=after_extra, screen_by_both=screen_by_both)
    assert found == expected


def test_the_versions_of_every_verdict_are_the_ones_of_services_ai() -> None:
    scoring = _constant("services/ai/app/assess/scoring.py", "SCORING_VERSION")
    prompt = _constant("services/ai/app/assess/prompt.py", "PROMPT_VERSION")
    # The label rules above are a copy of this scoring version: change them together.
    assert (scoring, prompt) == ("scoring-v6", "assess-v6")
    seen = 0
    for line in _lines():
        for item in line["items"]:
            verdict = item.get("verdict")
            if verdict is None:
                continue
            seen += 1
            assert verdict["scoring_version"] == scoring, line["order_code"]
            assert verdict["prompt_version"] == prompt, line["order_code"]
    assert seen == 5


def test_the_file_is_utf_8_without_a_bom() -> None:
    raw = EXAMPLE_MANIFEST.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8")
    assert "\ufffd" not in text
    assert any(ord(char) > 127 for char in text)


def test_no_text_lost_its_accents() -> None:
    texts = [(key, text) for line in _lines() for key, text in _strings(line)]
    assert texts
    for key, text in texts:
        assert not LOST_ACCENT.search(text), f"{key}: {text}"
        assert "\ufffd" not in text, f"{key}: {text}"


def test_the_complaints_and_the_damage_places_are_real_vietnamese() -> None:
    first = _lines()[0]["items"][0]
    assert first["complaint_text"] == "Ly bị mẻ một miếng ở miệng ly."
    assert first["classification"]["damage_location_vi"] == "miệng ly"
    assert _lines()[1]["items"][0]["complaint_text"] == "Bình nước giao tới có màu nhạt hơn ảnh của shop."


def test_the_weights_of_every_signal_are_the_public_ones() -> None:
    assert sum(WEIGHTS_PCT.values()) == 100
    for line in _lines():
        for item in line["items"]:
            for signal in item.get("verdict", {}).get("signals", []):
                assert signal["weight_pct"] == WEIGHTS_PCT[signal["key"]]


def test_each_verdict_has_the_score_and_label_the_formula_gives() -> None:
    seen = 0
    for line in _lines():
        for item in line["items"]:
            verdict = item.get("verdict")
            if verdict is None:
                continue
            seen += 1
            statuses = {signal["key"]: signal["status"] for signal in verdict["signals"]}
            assert set(statuses) == set(WEIGHTS_PCT)
            where = f"{line['order_code']} {verdict['item_id']}"
            score = trust_score(statuses)
            assert verdict["trust_score"] == score, where
            wrong_item = item["classification"]["group"] == "wrong_item"
            expected = label(score, statuses, set(verdict["hard_rules"]), wrong_item=wrong_item)
            assert verdict["label"] == expected, where
            action = {"trusted": "refund", "need_more_evidence": "request_more_evidence"}
            assert verdict["suggested_action"] == action.get(expected, "human_review"), where
    assert seen == 5


def test_the_example_covers_the_three_labels() -> None:
    labels = {item["verdict"]["label"] for line in _lines() for item in line["items"] if "verdict" in item}
    assert labels == {"trusted", "need_more_evidence", "suspected_fake"}


def test_the_verdicts_talk_about_the_product_of_their_line() -> None:
    names = {1: r"\bly\b", 3: r"\bbình nước\b"}
    for line in _lines():
        for item in line["items"]:
            if "verdict" not in item:
                continue
            text = " ".join(text.lower() for _, text in _strings(item["verdict"]))
            assert re.search(names[item["product"]], text), line["order_code"]
            other = [pattern for number, pattern in names.items() if number != item["product"]]
            assert not any(re.search(pattern, text) for pattern in other), line["order_code"]
            assert "chén" not in text, line["order_code"]


def test_the_classify_prompt_version_of_the_row_is_the_one_of_services_ai() -> None:
    from scripts import seed_demo

    source = (REPO_ROOT / "services" / "ai" / "app" / "classify" / "prompt.py").read_text(encoding="utf-8")
    found = re.search(r'^PROMPT_VERSION\s*=\s*"([^"]+)"', source, re.MULTILINE)
    if found is None:
        pytest.fail("PROMPT_VERSION not found in services/ai/app/classify/prompt.py")
    assert seed_demo.CLASSIFY_PROMPT_VERSION == found.group(1) == "classify-v4"


def test_the_reply_drafts_of_every_line_name_the_order_code_of_that_line() -> None:
    drafts = 0
    for line in _lines():
        for item in line["items"]:
            for kind, text in item.get("verdict", {}).get("reply_drafts", {}).items():
                drafts += 1
                assert line["order_code"] in text, f"{line['order_code']} {kind}"
                others = {other["order_code"] for other in _lines()} - {line["order_code"]}
                assert not any(code in text for code in others), f"{line['order_code']} {kind}"
                assert "DH-" not in text, f"{line['order_code']} {kind}"
    assert drafts == 15


def test_a_line_with_a_quantity_above_one_has_a_request() -> None:
    quantities = [item["quantity"] for line in _lines() for item in line["items"]]
    assert max(quantities) >= 2
    assert all(1 <= quantity <= 99 for quantity in quantities)
    assert any(item["quantity"] >= 2 and "verdict" in item for line in _lines() for item in line["items"])


def test_the_encoding_check_of_the_task_card_passes() -> None:
    for path in (EXAMPLE_MANIFEST, EXAMPLE_MANIFEST.with_name("README.md")):
        raw = path.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf")
        text = raw.decode("utf-8")
        assert not re.search(r"\w\?\w", text), path.name
        assert not re.search(r"Ã|áº|Ä‘|\ufffd", text), path.name
