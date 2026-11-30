"""Shared by the check_beat tests: inputs, observations, frames, runners and the checks every result must pass."""

from __future__ import annotations

import importlib.util
import io
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

from PIL import Image

from app.check_beat import check_beat
from app.llm.fake import FakeJSON, FakeLLMClient, FakeReply, fake_runner
from app.llm.runner import LLMRunner
from app.schemas.generated import BeatCheckInput, BeatCheckResult
from tests.challenge.helpers import model_errors

REQUEST_ID = "01KB2Y3J6Q8W4N5T7V9XAC0DEF"
KEY_PREFIX = f"frames/k7m4q2xa/{REQUEST_ID}"


def frame_key(beat: int, number: int) -> str:
    return f"{KEY_PREFIX}/b{beat}-a1-f{number}.jpg"


COMPARE_KEY = f"{KEY_PREFIX}/b1-a2-f1.jpg"


def item(number: int = 1, **overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "item_id": f"i{number}",
        "product_name": "Cốc sứ trắng",
        "item_label": f"Cốc sứ trắng (món {number}/2)",
        "group": "physical_damage",
        "wrong_item_kind": None,
        "damage_location_vi": "miệng cốc",
    }
    return data | overrides


def make_input(role: str = "closeup", **overrides: Any) -> BeatCheckInput:
    """A valid input of ``role`` with the parameters the passing observations of ``passing`` match."""
    data: dict[str, Any]
    if role == "overview":
        data = {
            "beat_index": 1,
            "role": "overview",
            "template_id": "overview_fingers",
            "params": {"fingers": 3, "hand_side": "left"},
            "instruction_vi": "Đặt Cốc sứ trắng (món 1/2) và Cốc sứ trắng (món 2/2) trong khung, giơ 3 ngón tay.",
            "items": [item(1), item(2)],
            "compare_frame_key": None,
        }
    elif role == "rotate":
        data = {
            "beat_index": 3,
            "role": "rotate",
            "template_id": "rotate_view",
            "params": {"rotate": "right"},
            "instruction_vi": "Xoay Cốc sứ trắng (món 1/2) sang phải.",
            "items": [item(1)],
            "compare_frame_key": COMPARE_KEY,
        }
    else:
        data = {
            "beat_index": 2,
            "role": role,
            "template_id": "closeup_point",
            "params": {"point_from": "top"},
            "instruction_vi": "Đưa máy lại gần Cốc sứ trắng (món 1/2), chỉ vào miệng cốc từ phía trên.",
            "items": [item(1)],
            "compare_frame_key": COMPARE_KEY,
        }
    base: dict[str, Any] = {
        "request_id": REQUEST_ID,
        "attempt": 1,
        "frame_keys": [frame_key(data["beat_index"], n) for n in range(3)],
    }
    return BeatCheckInput.model_validate(base | data | overrides)


def passing(role: str = "closeup", **overrides: Any) -> dict[str, Any]:
    """Observations that pass ``make_input(role)``, two frames described. ``overrides`` change single fields."""
    base: dict[str, Any] = {
        "frame_quality": ["ok", "ok"],
        "product_visible": True,
        "whole_product_visible": None,
        "hand_visible": None,
        "finger_count": None,
        "hand_side": None,
        "pointing_from": None,
        "points_at_damage": None,
        "damage_visible": None,
        "damage_location": None,
        "view_changed": None,
        "rotation": None,
        "same_object_as_compare": None,
        "code_read": None,
        "label_text": None,
        "screen_or_print_visible": False,
    }
    if role == "overview":
        base |= {"whole_product_visible": True, "hand_visible": True, "finger_count": 3, "hand_side": "left"}
    elif role == "rotate":
        base |= {"view_changed": True, "rotation": "right", "same_object_as_compare": True}
    else:
        base |= {
            "hand_visible": True,
            "finger_count": 1,
            "pointing_from": "top",
            "points_at_damage": True,
            "damage_visible": True,
            "damage_location": "miệng cốc",
            "same_object_as_compare": True,
        }
    return base | overrides


def jpeg(color: tuple[int, int, int], size: tuple[int, int] = (64, 48)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="JPEG")
    return buffer.getvalue()


class DictFrames:
    """A ``FrameReader`` with one different image per key; ``reads`` records the order of the reads."""

    def __init__(self, images: dict[str, bytes] | None = None) -> None:
        self.images = images if images is not None else {}
        self.reads: list[str] = []

    def read(self, s3_key: str) -> bytes:
        self.reads.append(s3_key)
        return self.images[s3_key]


def frames_for(beat_input: BeatCheckInput) -> DictFrames:
    """A different JPEG for every key of the input, so a test can tell which image went where."""
    keys = [*beat_input.frame_keys, *([beat_input.compare_frame_key] if beat_input.compare_frame_key else [])]
    return DictFrames({key: jpeg((20 * (number + 1), 10 * number, 200 - number)) for number, key in enumerate(keys)})


def runner_for(*replies: FakeReply) -> tuple[LLMRunner, FakeLLMClient]:
    client = FakeLLMClient(script={"check_beat": list(replies)})
    return fake_runner(client), client


def run_check(
    beat_input: BeatCheckInput, observations: dict[str, Any]
) -> tuple[BeatCheckResult, FakeLLMClient, DictFrames]:
    runner, client = runner_for(FakeJSON(observations))
    frames = frames_for(beat_input)
    result = check_beat(beat_input, runner, images=frames)
    return result, client, frames


def assert_valid(result: BeatCheckResult) -> None:
    """The result passes ``#/$defs/beat_check_result`` of the contract bundle."""
    assert model_errors("beat_check_result", result) == []


EVAL_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "eval_check_beat.py"


def load_eval_script() -> ModuleType:
    """scripts/eval_check_beat.py as a module (scripts/ is not a package)."""
    spec = importlib.util.spec_from_file_location("eval_check_beat_under_test", EVAL_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = sys.modules.get(spec.name) or importlib.util.module_from_spec(spec)
    if spec.name not in sys.modules:
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    return module
