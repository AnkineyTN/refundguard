"""The error of the assistant package (docs/contracts/ai.md section 2)."""

from __future__ import annotations

from collections.abc import Sequence

from app.llm.errors import MAX_MESSAGE_CHARS
from app.schemas.generated import AiErrorCode, LlmUsage


class AssistantError(Exception):
    """``assistant`` cannot give a step: the model failed. ``usages`` has one row per attempt made."""

    def __init__(self, code: AiErrorCode, message: str, *, usages: Sequence[LlmUsage] | None = None) -> None:
        text = (message.strip() or code.value)[:MAX_MESSAGE_CHARS]
        super().__init__(text)
        self.code = code
        self.message = text
        self.usages: list[LlmUsage] = list(usages) if usages else []
