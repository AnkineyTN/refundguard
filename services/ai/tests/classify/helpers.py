"""Shared by the classify tests: inputs, model answers, runners and the checks every result must pass."""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

from app.challenge.catalog import load_catalog
from app.classify.rules import result_violations
from app.llm.config import FAKE_FAST_MODEL, FAKE_STRONG_MODEL, LLMSettings
from app.llm.fake import FakeJSON, FakeLLMClient, FakeReply, fake_runner
from app.llm.runner import LLMRunner
from app.llm.types import LLMCall, RawLLMResponse
from app.schemas.generated import (
    BeatCatalog,
    ClassificationSource,
    ClassifyInput,
    ClassifyResult,
    ComplaintGroup,
    LlmProvider,
)
from tests.challenge.helpers import model_errors

CATALOG: BeatCatalog = load_catalog()
REQUEST_ID = "01KB2Y3J6Q8W4N5T7V9XAC0DEF"

NAMES = ["Bình gốm men lam", "Đĩa gốm men lam", "Cốc sứ trắng", "Áo thun cổ tròn", "Khăn lau bếp", "Túi vải"]


def make_input(count: int = 1, **overrides: Any) -> ClassifyInput:
    """A request of ``count`` items with ULIDs from ``ulid(0)`` on."""
    data: dict[str, Any] = {
        "request_id": REQUEST_ID,
        "order_value_vnd": 350_000,
        "items": [
            {
                "item_id": f"i{index + 1}",
                "product_name": NAMES[index % len(NAMES)],
                "item_label": NAMES[index % len(NAMES)],
                "complaint_text": f"Hàng giao tới bị hỏng ở miệng, món số {index}.",
            }
            for index in range(count)
        ],
    }
    return ClassifyInput.model_validate(data | overrides)


def item_answer(index: int, **overrides: Any) -> dict[str, Any]:
    """A valid model answer for item ``index``: group (a), damage at "miệng"."""
    answer: dict[str, Any] = {
        "item_id": f"i{index + 1}",
        "group": "physical_damage",
        "wrong_item_kind": None,
        "damage_location_vi": "miệng bình",
        "product_mismatch": False,
        "product_mismatch_note_vi": None,
    }
    return answer | overrides


def model_answer(count: int = 1, per_item: dict[int, dict[str, Any]] | None = None) -> dict[str, Any]:
    """A valid answer for ``count`` items; ``per_item[i]`` overrides fields of item ``i``."""
    per_item = per_item or {}
    return {"items": [item_answer(i, **per_item.get(i, {})) for i in range(count)]}


def answer(count: int = 1, per_item: dict[int, dict[str, Any]] | None = None) -> FakeJSON:
    return FakeJSON(model_answer(count, per_item))


def runner_for(*replies: FakeReply) -> tuple[LLMRunner, FakeLLMClient]:
    """A runner over a fake client that answers the classify task with ``replies`` in order, never sleeping."""
    client = FakeLLMClient(script={"classify": list(replies)})
    return fake_runner(client), client


class RaisingClient:
    """An LLMClient that raises the error made by ``make_error`` on every call."""

    provider: LlmProvider = LlmProvider.fake

    def __init__(self, make_error: Callable[[], Exception]) -> None:
        self._make_error = make_error
        self.calls: list[LLMCall] = []

    def complete_json(self, call: LLMCall) -> RawLLMResponse:
        self.calls.append(call)
        raise self._make_error()


def runner_that_raises(make_error: Callable[[], Exception]) -> tuple[LLMRunner, RaisingClient]:
    client = RaisingClient(make_error)
    settings = LLMSettings(fast_model=FAKE_FAST_MODEL, strong_model=FAKE_STRONG_MODEL)
    return LLMRunner(client, settings, sleep=lambda _seconds: None), client


def assert_valid(result: ClassifyResult, input: ClassifyInput) -> None:
    """The result passes ``#/$defs/classify_result`` of the contract bundle (rules included) and our own checks."""
    assert model_errors("classify_result", result) == []
    assert result_violations(result, input) == []


def assert_fallback(result: ClassifyResult, input: ClassifyInput) -> None:
    classification = result.classification
    assert classification.source is ClassificationSource.fallback
    assert [item.item_id for item in classification.items] == [item.item_id for item in input.items]
    for item in classification.items:
        assert item.group is ComplaintGroup.physical_damage
        assert item.wrong_item_kind is None
        assert item.damage_location_vi is None
        assert item.product_mismatch is False
        assert item.product_mismatch_note_vi is None
    assert result.challenge is not None
    assert_valid(result, input)


EVAL_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "eval_classify.py"


def load_eval_script() -> ModuleType:
    """scripts/eval_classify.py as a module (scripts/ is not a package)."""
    spec = importlib.util.spec_from_file_location("eval_classify_under_test", EVAL_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = sys.modules.get(spec.name) or importlib.util.module_from_spec(spec)
    if spec.name not in sys.modules:
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    return module
