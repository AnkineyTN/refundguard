"""Plain data types passed between the runner and the provider adapters (docs/contracts/llm.md section 2)."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Any, Literal

from app.schemas.generated import LlmTask, LlmTier

MediaType = Literal["image/jpeg", "image/png"]


@dataclass(frozen=True)
class ImageInput:
    data_b64: str
    """Standard base64, no line breaks."""
    media_type: MediaType = "image/jpeg"

    @classmethod
    def from_bytes(cls, data: bytes, media_type: MediaType = "image/jpeg") -> ImageInput:
        return cls(data_b64=base64.b64encode(data).decode("ascii"), media_type=media_type)


@dataclass(frozen=True)
class LLMCall:
    """Runner -> adapter."""

    task: LlmTask
    tier: LlmTier
    model: str
    system: str
    user_text: str
    images: tuple[ImageInput, ...]
    json_schema: dict[str, Any]
    """The full schema from ``output_model.model_json_schema()``; adapters clean it for their provider."""
    max_output_tokens: int
    timeout_s: float


@dataclass(frozen=True)
class RawLLMResponse:
    """Adapter -> runner."""

    text: str
    """The JSON the model wrote, not parsed yet."""
    input_tokens: int
    output_tokens: int
    model: str
    """The model that really answered, which can differ from the one asked for when the API falls back."""
