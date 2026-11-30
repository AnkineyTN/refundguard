"""Shared helpers for the assess tests. Nothing here touches S3 or the network."""

from __future__ import annotations

import copy
import io
import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from PIL import Image

from app.assess import assess
from app.llm.fake import FakeJSON, FakeLLMClient, FakeReply, fake_runner
from app.schemas.generated import AssessInput, LlmTask, Verdict

REPO_ROOT = Path(__file__).resolve().parents[4]
CONTRACTS = REPO_ROOT / "contracts"
EXAMPLE_INPUT: dict[str, Any] = json.loads(
    (CONTRACTS / "examples" / "valid" / "ai_assess_request.docs.json").read_text(encoding="utf-8")
)["input"]
BUNDLE: dict[str, Any] = json.loads((CONTRACTS / "generated" / "bundle.schema.json").read_text(encoding="utf-8"))
VERDICT_VALIDATOR = Draft202012Validator({"$ref": "#/$defs/verdict", "$defs": BUNDLE["$defs"]})

Mutation = Callable[[dict[str, Any]], None]


def jpeg(width: int = 640, height: int = 480, color: tuple[int, int, int] = (20, 20, 20)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), color).save(out, format="JPEG")
    return out.getvalue()


class StubReader:
    """FrameReader that remembers what was read, in order.

    Without ``data`` every key gets its own picture, a different width for each key, so a test can tell from a
    decoded image which key it came from (``size_of``). With ``data`` every key returns those bytes.
    """

    def __init__(self, *, data: bytes | None = None, broken: dict[str, Exception] | None = None) -> None:
        self.data = data
        self.broken = broken or {}
        self.reads: list[str] = []
        self._widths: dict[str, int] = {}

    def size_of(self, s3_key: str) -> tuple[int, int]:
        """Width and height of the picture returned for ``s3_key`` (when no fixed ``data`` is set)."""
        width = self._widths.setdefault(s3_key, 320 + 16 * len(self._widths))
        return width, 240

    def read(self, s3_key: str) -> bytes:
        self.reads.append(s3_key)
        if s3_key in self.broken:
            raise self.broken[s3_key]
        if self.data is not None:
            return self.data
        width, height = self.size_of(s3_key)
        return jpeg(width, height)


def make_input(*mutations: Mutation) -> AssessInput:
    """The documented example input (3 beats, one late rotate attempt), changed by ``mutations`` on the raw dict."""
    raw = copy.deepcopy(EXAMPLE_INPUT)
    for mutate in mutations:
        mutate(raw)
    return AssessInput.model_validate(raw)


def beat_of(raw: dict[str, Any], role: str) -> dict[str, Any]:
    return next(b for b in raw["beats"] if b["role"] == role)


def drop_rotate(raw: dict[str, Any]) -> None:
    raw["beats"] = [b for b in raw["beats"] if b["role"] != "rotate"]


def fail_beat(role: str, outcome: str = "fail") -> Mutation:
    """Make every attempt of the beat end with ``outcome`` (``late`` also removes frames and checks)."""

    def mutate(raw: dict[str, Any]) -> None:
        beat = beat_of(raw, role)
        beat["status"] = "failed"
        for attempt in beat["attempts"]:
            attempt["outcome"] = outcome
            if outcome == "late":
                attempt["frame_keys"] = []
                attempt["check"] = None
                attempt["capture_meta"] = None
                attempt["completed_at"] = None
            elif attempt["check"] is not None:
                attempt["check"]["outcome"] = "fail"

    return mutate


def late_first_attempt(role: str) -> Mutation:
    """The first attempt of the beat ran out of time (no frames, no check, no meta); the retake is kept."""

    def mutate(raw: dict[str, Any]) -> None:
        first = beat_of(raw, role)["attempts"][0]
        first["outcome"] = "late"
        first["frame_keys"] = []
        first["check"] = None
        first["capture_meta"] = None
        first["completed_at"] = None

    return mutate


def pass_first_attempt(role: str) -> Mutation:
    """The first attempt of the beat passes at once; the other attempts stay as they are."""

    def mutate(raw: dict[str, Any]) -> None:
        first = beat_of(raw, role)["attempts"][0]
        first["outcome"] = "pass"
        if first["check"] is not None:
            first["check"]["outcome"] = "pass"

    return mutate


def set_meta(**changes: Any) -> Mutation:
    """Change capture_meta fields on every attempt that has them."""

    def mutate(raw: dict[str, Any]) -> None:
        for beat in raw["beats"]:
            for attempt in beat["attempts"]:
                if attempt["capture_meta"] is not None:
                    attempt["capture_meta"].update(changes)

    return mutate


def set_fields(**changes: Any) -> Mutation:
    def mutate(raw: dict[str, Any]) -> None:
        raw.update(changes)

    return mutate


def group_b(kind: str) -> Mutation:
    def mutate(raw: dict[str, Any]) -> None:
        raw["group"] = "wrong_item"
        raw["wrong_item_kind"] = kind
        raw["damage_location_vi"] = None
        raw["complaint_text"] = "Shop giao sai, sản phẩm khác với ảnh trên trang bán hàng."

    return mutate


def observed(
    answer: str = "yes", text: str = "Ảnh cho thấy đúng như vậy.", refs: Sequence[tuple[str, str]] = ()
) -> dict[str, Any]:
    return {
        "answer": answer,
        "explanation_vi": text,
        "grid_refs": [{"image": image, "cell": cell} for image, cell in refs],
    }


def observations(**overrides: Any) -> dict[str, Any]:
    """A model answer in which every question is a yes, with ``overrides`` replacing top-level keys."""
    data: dict[str, Any] = {
        "same_object": observed("yes", "Cùng một chiếc bình ở các ảnh.", [("overview", "B2"), ("closeup", "B2")]),
        "damage_consistency": observed("yes", "Vết mẻ nằm cùng chỗ.", [("closeup", "B1")]),
        "reference_match": observed("yes", "Hoa văn khớp ảnh gốc.", [("reference_1", "B3")]),
        "claim_match": observed("yes", "Ảnh khớp lời khiếu nại.", [("closeup", "B1")]),
        "same_unit_as_sibling": None,
        "screen_or_print_visible": False,
        "summary_vi": "Chiếc bình có vết mẻ ở miệng. Hoa văn khớp ảnh gốc.",
        "damage_description_vi": "Miệng bình mẻ một miếng nhỏ.",
    }
    data.update(overrides)
    return data


def run_assess(
    assess_input: AssessInput,
    obs: dict[str, Any] | None = None,
    *,
    script: Sequence[FakeReply] | None = None,
    reader: StubReader | None = None,
) -> tuple[Verdict, FakeLLMClient, StubReader]:
    replies = list(script) if script is not None else [FakeJSON(obs if obs is not None else observations())]
    client = FakeLLMClient(script={LlmTask.assess: replies})
    stub = reader or StubReader()
    verdict = assess(assess_input, fake_runner(client), images=stub)
    return verdict, client, stub


def schema_errors(verdict: Verdict) -> list[str]:
    """Errors of the verdict against ``bundle.schema.json#/$defs/verdict``, rules of the two ajv-only defs included."""
    instance = json.loads(verdict.model_dump_json())
    return [f"{'/'.join(map(str, e.absolute_path))}: {e.message}" for e in VERDICT_VALIDATOR.iter_errors(instance)]
