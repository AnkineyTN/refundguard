"""The seller's assistant, endpoint 32 (docs/contracts/api.md "Trợ lý cho người bán", ai.md section 6b).

The loop runs here and the model runs in the AI function. Each round calls the AI function once in mode `assistant`;
the model either asks for up to 3 read-only tools (`assistant_tools.Tools`, always under the `shop_id` of the cookie) or
answers. The order of the checks: cookie (the route) -> body -> daily place (`429`) -> hard cost cap (`503`, place
given back) -> the loop.

- At most 4 rounds of tools; the call after the 4th, or after 18 seconds, carries `rounds_left: 0` and must answer.
- The clock is monotonic and starts when the request arrives. No tool round and no correction round starts after 18
  seconds; no AI call starts after 24 seconds, and an AI call is given up at the 24 seconds mark. At that point the
  answer is a fixed sentence with the steps done so far, or, when a correction round was running, the first answer
  without its wrong ids and with the sentence of the contract. API Gateway cuts at 29 seconds.
- The cost of every round, a failed one included, goes to `cost#<day>`. The cost of a call given up at 24 seconds is
  not known and is not counted.
- `cited_request_ids` and `drafts[].request_id` must be ids that a tool result of this very question held. A wrong
  id earns one correction round (`rejected_request_ids`); if it stays wrong the id is dropped and a sentence says so.
- `drafts[].text_vi` is the stored reply draft of the item (through `replies.drafts_for_seller`), never model text.
- Nothing is written but the two counters. The log has the number of rounds, tool names, tokens and an outcome code:
  never the question, the history, the answer, a complaint or a tool result.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import date, timedelta

from app import clock, cost, db, rate_limit
from app.ai_client import AiClient, AiUnavailable, get_ai_client
from app.assistant_tools import Tools
from app.config import Settings, get_settings
from app.errors import HttpError, ai_unavailable, daily_cap_reached, validation_failed
from app.replies import drafts_for_seller
from app.schemas.generated import (
    AiAssistantRequest,
    AiErrorResponse,
    ApiErrorCode,
    ApiFieldError,
    AssistantExecutedCall,
    AssistantReply,
    AssistantReplyDraft,
    AssistantReplyStep,
    AssistantRequest,
    AssistantStep,
    AssistantStepKind,
    AssistantTurnInput,
)

logger = logging.getLogger(__name__)

SCHEMA_VERSION = "1.0"
MAX_ROUNDS = 4  # rounds of tools per question (`rounds_left` starts here)
MAX_CALLS_PER_ROUND = 3
NO_NEW_ROUND_AFTER_S = 18.0  # after this: no tool round, no correction round; the next AI call must answer
GIVE_UP_AFTER_S = 24.0  # after this: no AI call; an AI call still running is given up
_VIETNAM_OFFSET = timedelta(hours=7)
_MAX_DRAFT_CHARS = 1000

COST_CAP_VI = "Hệ thống đã chạm giới hạn chi phí hôm nay, bạn thử lại ngày mai."
TOO_SLOW_VI = "Trợ lý chưa trả lời kịp, bạn thử hỏi ngắn hơn."
DROPPED_IDS_VI = "(Một số mã yêu cầu không kiểm được nên đã bỏ.)"
_EMPTY_QUESTION_VI = "Bạn chưa nhập câu hỏi."

# A test replaces this to move the clock of the loop without waiting.
_monotonic = time.monotonic


class _GaveUp(Exception):
    """The AI function did not answer before the 24 second mark."""


def _call_ai(ai: AiClient, request: AiAssistantRequest, timeout_s: float) -> AssistantStep | AiErrorResponse:
    """`ai.assistant(request)`, waited for at most `timeout_s` seconds. A call that is not back by then is left to
    finish on its own thread (its answer is dropped) and `_GaveUp` is raised. Anything the call raises is raised here."""
    if timeout_s <= 0:
        raise _GaveUp
    box: dict[str, AssistantStep | AiErrorResponse | BaseException] = {}

    def work() -> None:
        try:
            box["answer"] = ai.assistant(request)
        except BaseException as error:  # noqa: BLE001  handed to the caller's thread below
            box["answer"] = error

    worker = threading.Thread(target=work, name="assistant-ai-call", daemon=True)
    worker.start()
    worker.join(timeout_s)
    if worker.is_alive():
        raise _GaveUp
    answer = box["answer"]
    if isinstance(answer, BaseException):
        raise answer
    return answer


@dataclass(slots=True)
class _Answer:
    answer_vi: str
    cited_request_ids: list[str] = field(default_factory=list)
    drafts: list[AssistantReplyDraft] = field(default_factory=list)


@dataclass(slots=True)
class _Trace:
    """What the log says about a question: counts and codes only."""

    ai_calls: int = 0
    tools: list[str] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    outcome: str = "error"


class _Question:
    """The state of one question while the loop runs."""

    def __init__(
        self, shop_id: str, body: AssistantRequest, message: str, settings: Settings, ai: AiClient, started: float
    ) -> None:
        self.shop_id = shop_id
        self.body = body
        self.message = message
        self.settings = settings
        self.ai = ai
        self.started = started
        self.tools = Tools(shop_id)
        self.executed: list[AssistantExecutedCall] = []
        self.shown: list[AssistantReplyStep] = []
        self.seen: set[str] = set()  # the request ids that a tool result of this question held
        self.rounds_left = MAX_ROUNDS
        self.rejected: list[str] = []
        self.corrected = False
        self.first_answer: tuple[AssistantStep, list[str]] | None = None  # kept while the correction round runs
        self.trace = _Trace()

    def elapsed(self) -> float:
        return _monotonic() - self.started

    def _request(self, rounds_left: int) -> AiAssistantRequest:
        today: date = (clock.now() + _VIETNAM_OFFSET).date()
        return AiAssistantRequest(
            schema_version=SCHEMA_VERSION,
            mode="assistant",
            input=AssistantTurnInput(
                message=self.message,
                history=self.body.history,
                today=today,
                steps=list(self.executed),
                rounds_left=rounds_left,
                rejected_request_ids=list(self.rejected),
            ),
        )

    def run(self) -> _Answer:
        while True:
            elapsed = self.elapsed()
            if elapsed >= GIVE_UP_AFTER_S:
                return self._too_slow()
            if self.trace.ai_calls and cost.hard_cap_reached(self.settings):  # read before every round after the first
                return self._fixed(COST_CAP_VI, "cost_cap")
            must_answer = self.rounds_left == 0 or elapsed > NO_NEW_ROUND_AFTER_S or bool(self.rejected)
            request = self._request(0 if must_answer else self.rounds_left)
            try:
                self.trace.ai_calls += 1
                outcome = _call_ai(self.ai, request, GIVE_UP_AFTER_S - elapsed)
            except _GaveUp:
                return self._too_slow()
            except AiUnavailable:
                raise ai_unavailable() from None
            step = self._account(outcome)
            if step.kind is AssistantStepKind.tools:
                if must_answer:  # the function has to answer when no round is left; this is not usable
                    raise ai_unavailable()
                if self.elapsed() <= NO_NEW_ROUND_AFTER_S:  # a late tools step is not run: the next call must answer
                    self._run_tools(step)
                continue
            if not step.answer_vi:
                raise ai_unavailable()
            wrong = self._wrong_ids(step)
            if wrong and not self.corrected and self.elapsed() <= NO_NEW_ROUND_AFTER_S:
                self.corrected = True
                self.first_answer = (step, wrong)
                self.rejected = wrong[:10]
                continue
            return self._final(step, wrong)

    def _account(self, outcome: AssistantStep | AiErrorResponse) -> AssistantStep:
        """Add the cost of the call to the daily counter; an error answer is `502`."""
        if isinstance(outcome, AiErrorResponse):
            cost.add_usage(outcome.error.llm_usage)
            self.trace.outcome = outcome.error.code.value
            raise ai_unavailable()
        cost.add_usage(outcome.llm_usage)
        self.trace.input_tokens += sum(entry.input_tokens for entry in outcome.llm_usage)
        self.trace.output_tokens += sum(entry.output_tokens for entry in outcome.llm_usage)
        return outcome

    def _run_tools(self, step: AssistantStep) -> None:
        for call in step.calls[:MAX_CALLS_PER_ROUND]:
            run = self.tools.run(call)
            self.executed.append(AssistantExecutedCall(call=call, result=run.result))
            self.shown.append(run.step)
            self.seen.update(run.request_ids)
            self.trace.tools.append(call.tool.value)
        self.rounds_left -= 1

    def _wrong_ids(self, step: AssistantStep) -> list[str]:
        """The ids the answer cites or drafts for that no tool result of this question held, each once."""
        named = [*step.cited_request_ids, *(draft.request_id for draft in step.drafts)]
        return list(dict.fromkeys(request_id for request_id in named if request_id not in self.seen))

    def _final(self, step: AssistantStep, wrong: list[str]) -> _Answer:
        dropped = set(wrong)
        text = step.answer_vi or ""
        if wrong:
            text = f"{text} {DROPPED_IDS_VI}"
        cited = [request_id for request_id in dict.fromkeys(step.cited_request_ids) if request_id not in dropped]
        self.trace.outcome = "answer"
        return _Answer(text, cited, self._drafts_of(step, dropped))

    def _too_slow(self) -> _Answer:
        """The 24 second mark: the first answer when a correction round was running (without its wrong ids, and with
        the sentence of the contract), otherwise the fixed sentence."""
        if self.first_answer is not None:
            step, wrong = self.first_answer
            answer = self._final(step, wrong)
            self.trace.outcome = "too_slow"
            return answer
        return self._fixed(TOO_SLOW_VI, "too_slow")

    def _fixed(self, text: str, outcome: str) -> _Answer:
        self.trace.outcome = outcome
        return _Answer(text)

    def _drafts_of(self, step: AssistantStep, dropped: set[str]) -> list[AssistantReplyDraft]:
        """The stored reply draft of each item the model pointed at. An item with no conclusion, or no stored draft
        of that decision, is left out."""
        drafts: list[AssistantReplyDraft] = []
        refs = {
            (ref.request_id, ref.item_id, ref.decision): ref for ref in step.drafts if ref.request_id not in dropped
        }
        for ref in refs.values():
            row = db.get_item("requests", {"shop_id": self.shop_id, "request_id": ref.request_id}, attributes=["items"])
            item = next((entry for entry in (row or {}).get("items", []) if entry["item_id"] == ref.item_id), None)
            verdict = (item or {}).get("verdict") or {}
            stored = drafts_for_seller(verdict.get("reply_drafts"), self.shop_id) or {}
            text = stored.get(ref.decision.value)
            if isinstance(text, str) and 1 <= len(text) <= _MAX_DRAFT_CHARS:
                drafts.append(
                    AssistantReplyDraft(
                        request_id=ref.request_id, item_id=ref.item_id, decision=ref.decision, text_vi=text
                    )
                )
        return drafts


def _limit_reached(error: HttpError, limit: int) -> HttpError:
    """The `429` of the shared limiter, with the words of this endpoint."""
    return HttpError(
        429,
        ApiErrorCode.rate_limited,
        f"Hôm nay bạn đã hỏi đủ {limit} câu.",
        {"retry_after_s": error.details.retry_after_s},
    )


def ask(shop_id: str, body: AssistantRequest) -> AssistantReply:
    """Endpoint 32 for the shop of the cookie. The place of the daily limit is given back on `502` and `503` (and on a
    bug); a fixed answer keeps it."""
    started = _monotonic()
    settings = get_settings()
    message = body.message.strip()
    if not message:
        raise validation_failed([ApiFieldError(field="message", message_vi=_EMPTY_QUESTION_VI)])
    limit = settings.rate_assistant_per_shop_day
    now_s = clock.epoch_s()
    holds = rate_limit.Holds()
    question = _Question(shop_id, body, message, settings, get_ai_client(settings), started)
    try:
        try:
            holds.reserve(rate_limit.ASSISTANT, shop_id, limit, now_s)  # 429 rate_limited
        except HttpError as error:
            raise (_limit_reached(error, limit) if error.code is ApiErrorCode.rate_limited else error) from None
        if cost.hard_cap_reached(settings):
            raise daily_cap_reached()
        answer = question.run()
        return AssistantReply(
            answer_vi=answer.answer_vi,
            cited_request_ids=answer.cited_request_ids,
            drafts=answer.drafts,
            steps=question.shown,
            messages_left_today=max(0, limit - rate_limit.used(rate_limit.ASSISTANT, shop_id, now_s)),
        )
    except BaseException as error:
        holds.release_all()
        if isinstance(error, HttpError):
            question.trace.outcome = error.code.value
        raise
    finally:
        trace = question.trace
        logger.info(
            "assistant_question ai_calls=%d tools=%s input_tokens=%d output_tokens=%d elapsed_ms=%d outcome=%s",
            trace.ai_calls,
            ",".join(trace.tools) or "-",
            trace.input_tokens,
            trace.output_tokens,
            int(question.elapsed() * 1000),
            trace.outcome,
        )
