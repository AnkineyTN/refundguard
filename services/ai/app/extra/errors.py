"""Errors of the extra_beat mode."""

from __future__ import annotations

from app.schemas.generated import AiErrorCode


class ExtraBeatError(Exception):
    """The input of ``extra_beat`` cannot be used. ``code`` is always ``bad_input``; there is no model to fail."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.code = AiErrorCode.bad_input
        self.message = message
