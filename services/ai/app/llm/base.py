"""The interface every provider adapter implements (docs/contracts/llm.md section 2)."""

from __future__ import annotations

from typing import Protocol

from app.llm.types import LLMCall, RawLLMResponse
from app.schemas.generated import LlmProvider


class LLMClient(Protocol):
    """One model call, no retries and no validation: the runner does both.

    ``complete_json`` returns the model's JSON text or raises an ``LLMError`` subclass.
    """

    provider: LlmProvider

    def complete_json(self, call: LLMCall) -> RawLLMResponse: ...
