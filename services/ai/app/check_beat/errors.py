"""The error of the check_beat package (docs/contracts/ai.md section 2)."""

from __future__ import annotations

from collections.abc import Sequence

from app.llm.errors import MAX_MESSAGE_CHARS
from app.schemas.generated import AiErrorCode, LlmUsage


class BeatCheckError(Exception):
    """``check_beat`` cannot give a result. A5 turns it into an ``AiErrorResponse``.

    ``code`` is the ``AiErrorCode`` (a model error keeps its own code; ``bad_input`` is a request the package
    refuses before any model call; ``internal_error`` is a frame that cannot be read). ``usages`` has one row per
    model attempt made before the failure, so the API can still add the cost to the daily counter.
    """

    def __init__(self, code: AiErrorCode, message: str, *, usages: Sequence[LlmUsage] | None = None) -> None:
        text = (message.strip() or code.value)[:MAX_MESSAGE_CHARS]
        super().__init__(text)
        self.code = code
        self.message = text
        self.usages: list[LlmUsage] = list(usages) if usages else []
