"""The AI function as the API calls it (docs/contracts/ai.md sections 1 and 2, api.md section 7).

`AiClient` has one method per mode, and each takes and returns the envelope of `ai.md` section 2: a request model in,
the result model (`ClassifyResult`, `BeatCheckResult`, `Verdict`) or an `AiErrorResponse` out. A call that cannot be
made at all, or whose answer cannot be read, raises `AiUnavailable`; the caller decides what that means for its mode
(`502 ai_unavailable` for classify, `unclear` for check_beat, `needs_human` for assess).

- `FakeAiClient` answers from `contracts/examples/valid/` and counts every call, for tests and `AI_RUNTIME=fake`.
- `LambdaAiClient` invokes `AI_FUNCTION_NAME` synchronously (`RequestResponse`).
- `get_ai_client` picks one by `AI_RUNTIME`.

The request and response bodies hold complaint text and S3 keys, so nothing here logs them, and no error message
quotes them.
"""

from __future__ import annotations

import json
import math
import secrets
import threading
from collections import Counter, deque
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Any, Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from pydantic import BaseModel, ValidationError

from app.config import ConfigError, Settings, get_settings
from app.schemas.contract_json import to_contract_json
from app.schemas.generated import (
    AiAssessRequest,
    AiAssistantRequest,
    AiCheckBeatRequest,
    AiClassifyRequest,
    AiErrorResponse,
    AiExtraBeatRequest,
    AssistantStep,
    BeatCheckOutcome,
    BeatCheckResult,
    ClassifyResult,
    ComplaintGroup,
    ExtraBeatReason,
    ExtraBeatResult,
    HintCode,
    Verdict,
    WrongItemKind,
)

SCHEMA_VERSION = "1.0"
HIGH_VALUE_ORDER_VND = 1_000_000  # ai.md section 4 (`HIGH_VALUE_ORDER_VND`); only the fake needs it
_EXAMPLES = Path(__file__).resolve().parents[3] / "contracts" / "examples" / "valid"

CLASSIFY = "classify"
CHECK_BEAT = "check_beat"
ASSESS = "assess"
EXTRA_BEAT = "extra_beat"
ASSISTANT = "assistant"


class AiUnavailable(Exception):
    """The AI function could not be called, timed out, failed as a function, or answered with something unreadable.

    The message says which of those, and never holds payload text.
    """


class AiClient(Protocol):
    def classify(self, request: AiClassifyRequest) -> ClassifyResult | AiErrorResponse: ...

    def check_beat(self, request: AiCheckBeatRequest) -> BeatCheckResult | AiErrorResponse: ...

    def assess(self, request: AiAssessRequest) -> Verdict | AiErrorResponse: ...

    def extra_beat(self, request: AiExtraBeatRequest) -> ExtraBeatResult | AiErrorResponse: ...

    def assistant(self, request: AiAssistantRequest) -> AssistantStep | AiErrorResponse: ...


# ------------------------------------------------------------------------------------------------ the fake


def _example(name: str) -> dict[str, Any]:
    path = _EXAMPLES / name
    if not path.is_file():
        raise ConfigError("the fake AiClient needs contracts/examples/valid/ (it only runs from a repository checkout)")
    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


_DAMAGE_PLACE_VI = "miệng bình"
_SIZE_PLACE_VI = "nhãn cỡ ở cổ áo"
_FAIL_HINT_VI = "Số ngón tay chưa đúng yêu cầu. Giơ lại đúng số ngón tay."
_UNCLEAR_HINT_VI = "Ảnh chưa rõ. Giữ máy thật vững và chụp lại."
_MAX_INSTRUCTION = 300

# One entry of `FakeAiClient.assistant_script`.
type AssistantScript = (
    AssistantStep | AiErrorResponse | Exception | Callable[[AiAssistantRequest], AssistantStep | AiErrorResponse]
)


class FakeAiClient:
    """An `AiClient` that calls nothing. Its content is built from `contracts/examples/valid/`.

    A test steers it through plain attributes:

    - `groups[item_id]` and `wrong_item_kinds[item_id]`: the class a unit is given (default `physical_damage`);
    - `rotate_item_id`: the unit of the rotate beat (default: random, like the real function);
    - `beat_outcomes`: a queue; each `check_beat` pops one (default `pass`);
    - `fail_next(mode, failure)`: the next call of that mode raises `failure` (an exception such as `AiUnavailable`) or
      returns it (an `AiErrorResponse`);
    - `extra_beat_reasons[item_id]`: the `reason` of the `extra_beat` answer for a unit (default `ok`; `no_template`
      answers `extra_beat_result.no-template.json`, the others a result without a beat);
    - `cost_micros[mode]`: the cost each answer reports in its `llm_usage`;
    - `assistant_script` (B6a3): a queue for the `assistant` mode. Each call pops one entry: an `AssistantStep` or an
      `AiErrorResponse` to return, an exception to raise, or a function of the request that gives one of those (a test
      can move its clock inside it). With the queue empty, the answer follows `ai.md` section 6b: the example of
      `assistant_step.tools.json` while `steps` is empty and `rounds_left` is above 0, `assistant_step.answer.json`
      otherwise. `cost_micros["assistant"]`, when set, is the cost of those two examples.

    `calls[mode]` counts the calls and `requests[mode]` keeps the request models, for assertions.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.calls: Counter[str] = Counter()
        self.requests: dict[str, list[Any]] = {CLASSIFY: [], CHECK_BEAT: [], ASSESS: [], EXTRA_BEAT: [], ASSISTANT: []}
        self.assistant_script: deque[AssistantScript] = deque()
        self.groups: dict[str, ComplaintGroup] = {}
        self.wrong_item_kinds: dict[str, WrongItemKind] = {}
        self.rotate_item_id: str | None = None
        self.extra_beat_reasons: dict[str, ExtraBeatReason] = {}
        self.beat_outcomes: deque[BeatCheckOutcome] = deque()
        self.cost_micros: dict[str, int] = {CLASSIFY: 243, CHECK_BEAT: 341, ASSESS: 6000}
        self._failures: dict[str, deque[Exception | AiErrorResponse]] = {
            CLASSIFY: deque(),
            CHECK_BEAT: deque(),
            ASSESS: deque(),
            EXTRA_BEAT: deque(),
            ASSISTANT: deque(),
        }

    # ---- steering
    def fail_next(self, mode: str, failure: Exception | AiErrorResponse) -> None:
        self._failures[mode].append(failure)

    @property
    def total_calls(self) -> int:
        return sum(self.calls.values())

    def _enter(self, mode: str, request: BaseModel) -> Exception | AiErrorResponse | None:
        with self._lock:
            self.calls[mode] += 1
            self.requests[mode].append(request)
            return self._failures[mode].popleft() if self._failures[mode] else None

    @staticmethod
    def _raise_or_return(failure: Exception | AiErrorResponse) -> AiErrorResponse:
        if isinstance(failure, Exception):
            raise failure
        return failure

    def _usage(self, mode: str, tier: str = "fast") -> list[dict[str, Any]]:
        if mode == CLASSIFY:
            usage = _example("classify_result.physical-damage.json")["classification"]["llm_usage"]
        elif mode == CHECK_BEAT:
            usage = _example("beat_check_result.pass.json")["llm_usage"]
        else:
            usage = _example("verdict.trusted.json")["llm_usage"]
        entry = deepcopy(usage[0])
        entry["cost_usd_micros"] = self.cost_micros[mode]
        entry["tier"] = tier
        return [entry]

    # ---- the three modes
    def classify(self, request: AiClassifyRequest) -> ClassifyResult | AiErrorResponse:
        failure = self._enter(CLASSIFY, request)
        if failure is not None:
            return self._raise_or_return(failure)
        items: list[dict[str, Any]] = []
        for unit in request.input.items:
            group = self.groups.get(unit.item_id, ComplaintGroup.physical_damage)
            kind = self.wrong_item_kinds.get(unit.item_id) if group is ComplaintGroup.wrong_item else None
            place: str | None = _DAMAGE_PLACE_VI
            if group is ComplaintGroup.not_verifiable:
                place = None
            elif kind is WrongItemKind.size:
                place = _SIZE_PLACE_VI
            items.append(
                {
                    "item_id": unit.item_id,
                    "group": group.value,
                    "wrong_item_kind": None if kind is None else kind.value,
                    "damage_location_vi": place,
                    "product_mismatch": False,
                    "product_mismatch_note_vi": None,
                }
            )
        challenge = self._challenge(request, items)
        return ClassifyResult.model_validate(
            {
                "schema_version": SCHEMA_VERSION,
                "classification": {
                    "schema_version": SCHEMA_VERSION,
                    "items": items,
                    "source": "model",
                    "prompt_version": "classify-v1",
                    "llm_usage": self._usage(CLASSIFY),
                },
                "challenge": challenge,
            }
        )

    def _challenge(self, request: AiClassifyRequest, items: list[dict[str, Any]]) -> dict[str, Any] | None:
        labels = {unit.item_id: unit.item_label for unit in request.input.items}
        units = [item for item in items if item["group"] != ComplaintGroup.not_verifiable.value]
        if not units:
            return None
        high_value = (request.input.order_value_vnd or 0) >= HIGH_VALUE_ORDER_VND
        group_count = math.ceil(len(units) / 4)
        base, extra = divmod(len(units), group_count)
        beats: list[dict[str, Any]] = []
        position = 0
        for group_number in range(group_count):
            size = base + (1 if group_number < extra else 0)
            members = units[position : position + size]
            position += size
            beats.append(self._overview(len(beats) + 1, members, labels, code=high_value and group_number == 0))
            for member in members:
                beats.append(self._closeup(len(beats) + 1, member, labels))
        rotate_id = self.rotate_item_id or secrets.choice([unit["item_id"] for unit in units])
        rotate_unit = next(unit for unit in units if unit["item_id"] == rotate_id)
        beats.append(self._rotate(len(beats) + 1, rotate_unit, labels))
        return {
            "schema_version": SCHEMA_VERSION,
            "catalog_version": "catalog-fake",
            "code_required": high_value,
            "beats": beats,
        }

    @staticmethod
    def _beat(
        index: int, role: str, template: str, item_ids: list[str], variants: list[tuple[dict[str, Any], str]]
    ) -> dict[str, Any]:
        return {
            "index": index,
            "role": role,
            "template_id": template,
            "item_ids": item_ids,
            "time_limit_s": 20,
            "variants": [
                {"attempt": number, "params": params, "instruction_vi": text[:_MAX_INSTRUCTION]}
                for number, (params, text) in enumerate(variants, start=1)
            ],
        }

    def _overview(
        self, index: int, members: list[dict[str, Any]], labels: dict[str, str], *, code: bool
    ) -> dict[str, Any]:
        names = ", ".join(labels[member["item_id"]] for member in members)
        variants: list[tuple[dict[str, Any], str]] = []
        for fingers, side, side_vi, number in ((2, "left", "trái", "305"), (4, "right", "phải", "718")):
            params: dict[str, Any] = {"fingers": fingers, "hand_side": side}
            text = f"Đặt {names} cạnh nhau trong khung, giơ {fingers} ngón tay bên {side_vi} các sản phẩm."
            if code:
                params["code"] = number
                text += f" Đặt cạnh các sản phẩm tờ giấy ghi số {number}."
            variants.append((params, text))
        return self._beat(index, "overview", "overview_fingers", [member["item_id"] for member in members], variants)

    def _closeup(self, index: int, member: dict[str, Any], labels: dict[str, str]) -> dict[str, Any]:
        is_size = member["wrong_item_kind"] == WrongItemKind.size.value
        label, place = labels[member["item_id"]], member["damage_location_vi"]
        variants = [
            ({"point_from": "top"}, f"Đưa máy lại gần {label}, dùng ngón trỏ chỉ vào {place} từ phía trên."),
            ({"point_from": "left"}, f"Đưa máy lại gần {label}, dùng ngón trỏ chỉ vào {place} từ bên trái."),
        ]
        return self._beat(index, "closeup", "size_label" if is_size else "closeup_point", [member["item_id"]], variants)

    def _rotate(self, index: int, member: dict[str, Any], labels: dict[str, str]) -> dict[str, Any]:
        label = labels[member["item_id"]]
        variants = [
            ({"rotate": "right"}, f"Xoay {label} sang phải để thấy mặt bên."),
            ({"rotate": "left"}, f"Xoay {label} sang trái để thấy mặt bên."),
        ]
        return self._beat(index, "rotate", "rotate_view", [member["item_id"]], variants)

    def check_beat(self, request: AiCheckBeatRequest) -> BeatCheckResult | AiErrorResponse:
        failure = self._enter(CHECK_BEAT, request)
        if failure is not None:
            return self._raise_or_return(failure)
        outcome = self.beat_outcomes.popleft() if self.beat_outcomes else BeatCheckOutcome.pass_
        result = _example("beat_check_result.pass.json")
        result["outcome"] = outcome.value
        result["llm_usage"] = self._usage(CHECK_BEAT)
        if outcome is BeatCheckOutcome.fail:
            result["hint_code"], result["hint_vi"] = HintCode.finger_count_mismatch.value, _FAIL_HINT_VI
        elif outcome is BeatCheckOutcome.unclear:
            result["hint_code"], result["hint_vi"] = HintCode.blurry.value, _UNCLEAR_HINT_VI
        return BeatCheckResult.model_validate(result)

    def assess(self, request: AiAssessRequest) -> Verdict | AiErrorResponse:
        failure = self._enter(ASSESS, request)
        if failure is not None:
            return self._raise_or_return(failure)
        verdict = _example("verdict.trusted.json")
        verdict["request_id"] = request.input.request_id
        verdict["item_id"] = request.input.item_id
        verdict["model_tier"] = request.input.tier.value
        verdict["llm_usage"] = self._usage(ASSESS, request.input.tier.value)
        return Verdict.model_validate(verdict)

    def extra_beat(self, request: AiExtraBeatRequest) -> ExtraBeatResult | AiErrorResponse:
        """`extra_beat_result.ok.json` with the unit, the beat index and the beat's `item_ids` of the request."""
        failure = self._enter(EXTRA_BEAT, request)
        if failure is not None:
            return self._raise_or_return(failure)
        reason = self.extra_beat_reasons.get(request.input.item_id, ExtraBeatReason.ok)
        if reason is ExtraBeatReason.ok:
            result = _example("extra_beat_result.ok.json")
            result["beat"]["index"] = request.input.index
            result["beat"]["item_ids"] = [request.input.item_id]
        else:
            result = _example("extra_beat_result.no-template.json")
            result["reason"] = reason.value
            if reason is not ExtraBeatReason.no_template:
                result["target_signal"] = None
        result["item_id"] = request.input.item_id
        return ExtraBeatResult.model_validate(result)

    def assistant(self, request: AiAssistantRequest) -> AssistantStep | AiErrorResponse:
        """One round of the seller's assistant: the next entry of `assistant_script`, or the example of the round."""
        failure = self._enter(ASSISTANT, request)
        if failure is not None:
            return self._raise_or_return(failure)
        with self._lock:
            scripted = self.assistant_script.popleft() if self.assistant_script else None
        if isinstance(scripted, Exception):
            raise scripted
        if scripted is not None:
            return scripted if isinstance(scripted, AssistantStep | AiErrorResponse) else scripted(request)
        first = not request.input.steps and request.input.rounds_left > 0
        step = _example("assistant_step.tools.json" if first else "assistant_step.answer.json")
        cost_micros = self.cost_micros.get(ASSISTANT)
        if cost_micros is not None:
            for entry in step["llm_usage"]:
                entry["cost_usd_micros"] = cost_micros
        return AssistantStep.model_validate(step)


# ------------------------------------------------------------------------------------------- the real one


class LambdaAiClient:
    """`lambda:Invoke`, synchronous, to `AI_FUNCTION_NAME` (`AI_RUNTIME=lambda`).

    The payload is the request in its wire form; the function answers with the result model, or with an
    `AiErrorResponse`. A failed call, a timeout, a `FunctionError` and an answer that is not valid JSON of the
    expected type all raise `AiUnavailable`. The client does not retry: a second try after a timeout could be paid
    for twice, and the buyer can send again.
    """

    def __init__(self, function_name: str, client: Any) -> None:
        if not function_name:
            raise ConfigError("AI_FUNCTION_NAME is required when AI_RUNTIME=lambda")
        self._function_name = function_name
        self._client = client

    def _invoke(self, request: BaseModel) -> dict[str, Any]:
        payload = json.dumps(to_contract_json(request), ensure_ascii=False).encode("utf-8")
        try:
            response = self._client.invoke(
                FunctionName=self._function_name, InvocationType="RequestResponse", Payload=payload
            )
            if response.get("FunctionError"):
                raise AiUnavailable("the AI function failed")
            raw = response["Payload"].read()
        except (BotoCoreError, ClientError) as error:
            raise AiUnavailable(f"the AI function could not be invoked ({type(error).__name__})") from None
        except (KeyError, AttributeError):
            raise AiUnavailable("the AI function gave no payload") from None
        try:
            answer = json.loads(raw)
        except ValueError:
            raise AiUnavailable("the AI function did not answer with JSON") from None
        if not isinstance(answer, dict):
            raise AiUnavailable("the AI function did not answer with an object")
        return answer

    def _parse[M: BaseModel](self, request: BaseModel, model: type[M]) -> M | AiErrorResponse:
        answer = self._invoke(request)
        try:
            if "error" in answer:
                return AiErrorResponse.model_validate(answer)
            return model.model_validate(answer)
        except ValidationError:
            raise AiUnavailable("the AI function answered with an unexpected shape") from None

    def classify(self, request: AiClassifyRequest) -> ClassifyResult | AiErrorResponse:
        return self._parse(request, ClassifyResult)

    def check_beat(self, request: AiCheckBeatRequest) -> BeatCheckResult | AiErrorResponse:
        return self._parse(request, BeatCheckResult)

    def assess(self, request: AiAssessRequest) -> Verdict | AiErrorResponse:
        return self._parse(request, Verdict)

    def extra_beat(self, request: AiExtraBeatRequest) -> ExtraBeatResult | AiErrorResponse:
        return self._parse(request, ExtraBeatResult)

    def assistant(self, request: AiAssistantRequest) -> AssistantStep | AiErrorResponse:
        return self._parse(request, AssistantStep)


# --------------------------------------------------------------------------------------------- choosing

_CACHE: dict[tuple[str, str, str, str, int], AiClient] = {}
_CACHE_LOCK = threading.Lock()


def reset_cache() -> None:
    """Forget the clients built so far. Tests call this so each one starts with a fresh `FakeAiClient`."""
    with _CACHE_LOCK:
        _CACHE.clear()


def get_ai_client(settings: Settings | None = None) -> AiClient:
    """The client for `AI_RUNTIME`. One per Lambda container (and one shared `FakeAiClient` per process)."""
    settings = settings or get_settings()
    # One `FakeAiClient` per process whatever the timeout, so the API and the pipeline share it in tests.
    timeout_s = 0 if settings.ai_runtime == "fake" else settings.ai_invoke_timeout_s
    key = (
        settings.ai_runtime,
        settings.ai_function_name,
        settings.ai_agent_runtime_arn,
        settings.aws_region,
        timeout_s,
    )
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached is not None:
            return cached
        client: AiClient
        if settings.ai_runtime == "fake":
            client = FakeAiClient()
        elif settings.ai_runtime == "lambda":
            config = Config(
                connect_timeout=3,
                read_timeout=settings.ai_invoke_timeout_s,
                retries={"max_attempts": 1, "mode": "standard"},
            )
            lambda_client: Any = boto3.client("lambda", region_name=settings.aws_region, config=config)
            client = LambdaAiClient(settings.ai_function_name, lambda_client)
        else:
            from app.agentcore_client import AgentCoreAiClient  # here, not on top: that module imports this one

            config = Config(
                connect_timeout=3,
                read_timeout=settings.ai_invoke_timeout_s,
                retries={"max_attempts": 1, "mode": "standard"},
            )
            runtime_client: Any = boto3.client("bedrock-agentcore", region_name=settings.aws_region, config=config)
            client = AgentCoreAiClient(settings.ai_agent_runtime_arn, runtime_client)
        _CACHE[key] = client
        return client
