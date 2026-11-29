"""Manual smoke test of the LLM layer against the real model API, for the A1 measurements.

It sends one image and asks how many fingers are raised, then prints the parsed JSON, the options the
request was sent with, the token counts, the latency and the cost. See docs/contracts/llm.md section 8.

    uv run --env-file .env python scripts/llm_smoke.py path/to/hand.jpg                 # fast tier (Haiku)
    uv run --env-file .env python scripts/llm_smoke.py path/to/hand.jpg --tier strong   # strong tier (Sonnet)
    uv run --env-file .env python scripts/llm_smoke.py path/to/hand.jpg --no-resize     # original size

Run it from ``services/ai``. ``.env`` is created from ``.env.example`` and holds ``TK_ANTHROPIC_API_KEY``.
EVERY RUN COSTS REAL MONEY (about 0.0002 USD fast, 0.003 USD strong). pytest never runs this script
against the real API, and neither does CI.

Exit codes: 0 success; 1 the LLM layer reported an error (its code is printed); 2 bad arguments,
an unreadable image or missing configuration. The API key is never printed.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import io
import json
import math
import os
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, TextIO

# The script lives in scripts/, so put the service root (the parent of scripts/) on the import path.
_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(_SERVICE_ROOT))

from pydantic import BaseModel, Field

from app.llm.errors import LLMConfigError, LLMError
from app.llm.factory import build_llm_runner
from app.llm.runner import LLMRunner
from app.llm.types import ImageInput
from app.schemas.generated import LlmTask, LlmTier

MAX_FRAME = (1024, 768)
"""The buyer's browser shrinks every frame to this size before upload; the smoke test does the same."""
JPEG_QUALITY = 85
MAX_IMAGE_BYTES = 5 * 1024 * 1024
"""The API rejects images over 5 MB, so such a request is refused here, before it costs anything."""
TOKENS_PER_TILE = 28

SYSTEM_PROMPT = (
    "You are a visual inspector in a smoke test. Describe only what is visible in the image and answer with "
    "JSON that matches the schema. Never guess about anything you cannot see."
)
USER_TEXT = (
    "Is a human hand visible in the image? If so, how many fingers are raised on it? A closed fist counts as "
    "0 fingers, and so does an image with no hand. Then rate the image quality."
)


class HandFingerAnswer(BaseModel):
    hand_visible: bool = Field(description="True when a human hand can be seen in the image.")
    finger_count: int = Field(ge=0, le=5, description="Number of fingers raised on the hand, 0 to 5.")
    image_quality: Literal["clear", "blurry", "dark", "other"] = Field(description="How readable the image is.")


class SmokeInputError(Exception):
    """The image cannot be used. Exit code 2."""


@dataclass(frozen=True)
class SmokeArgs:
    image: Path
    tier: LlmTier
    resize: bool


@dataclass(frozen=True)
class PreparedImage:
    image: ImageInput
    original_size: tuple[int, int]
    sent_size: tuple[int, int]
    sent_bytes: int
    resized: bool
    estimated_tokens: int


def parse_args(argv: Sequence[str] | None = None) -> SmokeArgs:
    parser = argparse.ArgumentParser(
        prog="llm_smoke.py",
        description="Send one image to the real model API and print the answer, options, tokens, latency and cost. "
        "Every run costs real money.",
    )
    parser.add_argument("image", type=Path, help="path to a photo of a hand")
    parser.add_argument(
        "--tier",
        choices=[tier.value for tier in LlmTier],
        default=LlmTier.fast.value,
        help="fast (Haiku, default) or strong (Sonnet)",
    )
    parser.add_argument(
        "--no-resize",
        dest="resize",
        action="store_false",
        help="send the image at its original size instead of fitting it into 1024 x 768",
    )
    parsed = parser.parse_args(argv)
    return SmokeArgs(image=parsed.image, tier=LlmTier(parsed.tier), resize=parsed.resize)


def estimate_image_tokens(width: int, height: int) -> int:
    """ceil(width / 28) * ceil(height / 28), the estimate used in docs/plan.md section 5."""
    return math.ceil(width / TOKENS_PER_TILE) * math.ceil(height / TOKENS_PER_TILE)


def encode_jpeg(image: Any) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=JPEG_QUALITY)
    return buffer.getvalue()


def prepare_image(path: Path, *, resize: bool = True) -> PreparedImage:
    """Read ``path`` and turn it into the JPEG that is sent: upright, RGB, optionally fitted into 1024 x 768.

    The aspect ratio is kept and a small image is never enlarged. No network is involved.
    """
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with Image.open(path) as opened:
            image = ImageOps.exif_transpose(opened).convert("RGB")  # as a camera preview shows it
    except FileNotFoundError:
        raise SmokeInputError(f"image not found: {path}") from None
    except (UnidentifiedImageError, Image.DecompressionBombError):
        raise SmokeInputError(f"not a readable image: {path}") from None
    except OSError as error:  # a directory, no permission, a truncated file...
        raise SmokeInputError(f"cannot read the image {path}: {error.strerror or error}") from None

    original_size = (image.width, image.height)
    if resize:
        image.thumbnail(MAX_FRAME, Image.Resampling.LANCZOS)
    sent_size = (image.width, image.height)
    data = encode_jpeg(image)
    if len(data) > MAX_IMAGE_BYTES:
        raise SmokeInputError(
            f"the encoded image is {len(data) / 1024 / 1024:.1f} MB, over the {MAX_IMAGE_BYTES // 1024 // 1024} MB API "
            "limit; drop --no-resize"
        )
    return PreparedImage(
        image=ImageInput(data_b64=base64.b64encode(data).decode("ascii"), media_type="image/jpeg"),
        original_size=original_size,
        sent_size=sent_size,
        sent_bytes=len(data),
        resized=sent_size != original_size,
        estimated_tokens=estimate_image_tokens(*sent_size),
    )


def redact(text: str, secrets: Iterable[str | None]) -> str:
    """Replace every secret that occurs in ``text`` by ``***``."""
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    return text


def describe_request(runner: LLMRunner, args: SmokeArgs, prepared: PreparedImage) -> dict[str, Any]:
    """What the request is sent with, without the prompt: the runner's choices plus the adapter's own options."""
    call = runner.build_call(
        task=LlmTask.check_beat,
        output_model=HandFingerAnswer,
        system=SYSTEM_PROMPT,
        user_text=USER_TEXT,
        images=[prepared.image],
        tier=args.tier,
    )
    request: dict[str, Any] = {
        "provider": runner.client.provider.value,
        "task": call.task.value,
        "tier": call.tier.value,
        "model": call.model,
        "max_output_tokens": call.max_output_tokens,
        "timeout_s": call.timeout_s,
    }
    describe = getattr(runner.client, "describe_request", None)
    if callable(describe):
        adapter = describe(call)
        for key in ("endpoint", "effort", "thinking", "betas", "fallbacks"):
            request[key] = adapter[key]
    request["image"] = {
        "file": args.image.name,
        "resized": prepared.resized,
        "original_size": list(prepared.original_size),
        "sent_size": list(prepared.sent_size),
        "sent_bytes": prepared.sent_bytes,
        "estimated_tokens": prepared.estimated_tokens,
    }
    return request


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    build_runner: Callable[[Mapping[str, str]], LLMRunner] = build_llm_runner,
) -> int:
    out = stdout if stdout is not None else sys.stdout
    err = stderr if stderr is not None else sys.stderr
    environment: Mapping[str, str] = os.environ if env is None else env
    secrets = [environment.get("TK_ANTHROPIC_API_KEY")]

    def fail(code: int, message: str) -> int:
        # ASCII only, so an odd character in an API message cannot crash a legacy Windows console
        print(redact(message, secrets).encode("ascii", "backslashreplace").decode("ascii"), file=err)
        return code

    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            args = parse_args(argv)
    except SystemExit as stop:  # argparse: 2 for bad arguments, 0 for --help
        return stop.code if isinstance(stop.code, int) else 2

    try:
        prepared = prepare_image(args.image, resize=args.resize)
    except SmokeInputError as error:
        return fail(2, f"error: {error}")
    try:
        runner = build_runner(environment)
    except LLMConfigError as error:
        return fail(2, f"configuration error: {error}")

    request = describe_request(runner, args, prepared)
    try:
        result = runner.run(
            task=LlmTask.check_beat,
            output_model=HandFingerAnswer,
            system=SYSTEM_PROMPT,
            user_text=USER_TEXT,
            images=[prepared.image],
            tier=args.tier,
        )
    except LLMError as error:
        spent = sum(usage.cost_usd_micros for usage in error.usages)
        attempts = len(error.usages)
        return fail(
            1,
            f"error: code={error.code.value} after {attempts} attempt{'' if attempts == 1 else 's'} "
            f"(cost {spent} micro-USD): {error}",
        )

    cost_micros = sum(usage.cost_usd_micros for usage in result.usages)
    report = {
        "answer": result.output.model_dump(mode="json"),
        "request": request,
        "usage": {
            "attempts": len(result.usages),
            "model": result.model,
            "input_tokens": sum(usage.input_tokens for usage in result.usages),
            "output_tokens": sum(usage.output_tokens for usage in result.usages),
            "latency_ms": sum(usage.latency_ms for usage in result.usages),
            "cost_usd_micros": cost_micros,
            "cost_usd": cost_micros / 1_000_000,
        },
        "attempts": [usage.model_dump(mode="json") for usage in result.usages],
    }
    print(redact(json.dumps(report, indent=2), secrets), file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
