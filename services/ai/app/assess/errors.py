"""The error ``assess`` raises (docs/contracts/ai.md section 2).

A5 turns it into an ``AiErrorResponse``: ``code`` and ``message`` go into ``AiError``, and ``usages`` into
``AiError.llm_usage``, so the API still adds up the cost of every model attempt made before the failure.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.llm.errors import MAX_MESSAGE_CHARS
from app.schemas.generated import AiErrorCode, LlmUsage


class AssessError(Exception):
    """``assess`` could not produce a verdict. It never returns a half-built ``Verdict``."""

    def __init__(self, code: AiErrorCode, message: str, usages: Sequence[LlmUsage] | None = None) -> None:
        message = (message.strip() or code.value)[:MAX_MESSAGE_CHARS]
        super().__init__(message)
        self.code = code
        self.message = message
        self.usages: list[LlmUsage] = list(usages) if usages else []
