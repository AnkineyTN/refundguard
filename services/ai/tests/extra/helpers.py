"""Shared by the extra_beat tests: inputs built from the documented example, and the contract checks."""

from __future__ import annotations

import copy
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from app.schemas.generated import ExtraBeatInput, ExtraBeatResult
from tests.challenge.helpers import contract_errors, model_errors

EXAMPLES = Path(__file__).resolve().parents[4] / "contracts" / "examples" / "valid"
REQUEST_EXAMPLE: dict[str, Any] = json.loads((EXAMPLES / "ai_extra_beat_request.docs.json").read_text(encoding="utf-8"))

ALL_PASS: dict[str, str] = {
    "challenge_compliance": "pass",
    "same_object": "pass",
    "damage_consistency": "pass",
    "reference_match": "pass",
    "claim_match": "pass",
    "capture_integrity": "pass",
}
"""Every signal passes; a test changes the ones it needs."""


def make_input(
    statuses: Mapping[str, str] | None = None,
    *,
    label: str = "need_more_evidence",
    hard_rules: list[str] | None = None,
    **overrides: Any,
) -> ExtraBeatInput:
    """The example input with the six signal statuses set from ``statuses`` (the rest pass).

    ``hard_rules`` are hard rule codes. ``overrides`` replace top-level fields of the input (``group``, ...).
    """
    raw = copy.deepcopy(REQUEST_EXAMPLE["input"])
    wanted = ALL_PASS | dict(statuses or {})
    for signal in raw["verdict"]["signals"]:
        signal["status"] = wanted[signal["key"]]
    raw["verdict"]["label"] = label
    raw["verdict"]["hard_rules"] = [{"code": code, "message_vi": "Luật cứng."} for code in hard_rules or []]
    return ExtraBeatInput.model_validate(raw | overrides)


def assert_valid(result: ExtraBeatResult) -> None:
    """The result passes ``extra_beat_result`` and its cross-field rule ``extra_beat_result_rule`` of the contract."""
    assert model_errors("extra_beat_result", result) == []
    assert model_errors("extra_beat_result_rule", result) == []


__all__ = ["ALL_PASS", "EXAMPLES", "assert_valid", "contract_errors", "make_input"]
