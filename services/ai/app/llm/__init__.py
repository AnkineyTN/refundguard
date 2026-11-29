"""The only place in ``services/ai`` that talks to a model provider (docs/contracts/llm.md).

Callers build a runner with ``build_llm_runner`` and call ``LLMRunner.run``. The Anthropic adapter lives in
``app.llm.anthropic_client`` and is imported lazily by the factory, so importing this package never loads the SDK.
"""

from app.llm.base import LLMClient
from app.llm.errors import (
    LLMBadOutputError,
    LLMBadRequestError,
    LLMConfigError,
    LLMError,
    LLMRateLimitError,
    LLMRefusedError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from app.llm.factory import build_llm_runner
from app.llm.runner import LLMResult, LLMRunner
from app.llm.types import ImageInput, LLMCall, RawLLMResponse

__all__ = [
    "ImageInput",
    "LLMBadOutputError",
    "LLMBadRequestError",
    "LLMCall",
    "LLMClient",
    "LLMConfigError",
    "LLMError",
    "LLMRateLimitError",
    "LLMRefusedError",
    "LLMResult",
    "LLMRunner",
    "LLMTimeoutError",
    "LLMUnavailableError",
    "RawLLMResponse",
    "build_llm_runner",
]
