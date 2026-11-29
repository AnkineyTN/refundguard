"""Frames of a beat: which ones go to the model, in which order and under which name.

The package reads frames through a ``FrameReader`` (the real one, on S3, is written by A5). Of the frames of an
attempt, the model gets the middle and the last one (all of them when the attempt has fewer than 3), then the
frame to compare with when there is one. The names in the prompt are ``frame_1``, ``frame_2`` and ``compare``.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Protocol

from PIL import Image

from app.check_beat.errors import BeatCheckError
from app.llm.types import ImageInput, MediaType
from app.schemas.generated import AiErrorCode, BeatCheckInput

MAX_LONG_SIDE = 1024
MAX_SHORT_SIDE = 768
JPEG_QUALITY = 85
COMPARE_NAME = "compare"

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPEG_MAGIC = b"\xff\xd8\xff"


class FrameReader(Protocol):
    """Reads one frame from storage by its S3 key (the same protocol as the one of A4)."""

    def read(self, s3_key: str) -> bytes: ...


@dataclass(frozen=True)
class BeatImages:
    images: tuple[ImageInput, ...]
    names: tuple[str, ...]
    """One name per image, in the same order: ``frame_1``, ``frame_2``, then ``compare`` when present."""
    frame_indexes: tuple[int, ...]
    """For each frame (not the compare image), its index among the uploaded frames (0-2)."""


def frame_indexes_to_send(frame_count: int) -> tuple[int, ...]:
    """The middle and the last frame of three; both of two; the only one of one."""
    if frame_count >= 3:
        return (1, 2)
    return tuple(range(frame_count))


def load_images(beat_input: BeatCheckInput, reader: FrameReader) -> BeatImages:
    """Read, shrink and name the images of a beat. Raises ``BeatCheckError`` when a frame cannot be used."""
    indexes = frame_indexes_to_send(len(beat_input.frame_keys))
    images: list[ImageInput] = []
    names: list[str] = []
    for position, index in enumerate(indexes, start=1):
        images.append(_read_image(reader, beat_input.frame_keys[index]))
        names.append(f"frame_{position}")
    if beat_input.compare_frame_key is not None:
        images.append(_read_image(reader, beat_input.compare_frame_key))
        names.append(COMPARE_NAME)
    return BeatImages(images=tuple(images), names=tuple(names), frame_indexes=indexes)


def _read_image(reader: FrameReader, key: str) -> ImageInput:
    try:
        data = reader.read(key)
    except Exception as error:  # a storage error of any kind: the beat cannot be checked
        raise BeatCheckError(AiErrorCode.internal_error, f"cannot read a frame: {type(error).__name__}") from error
    return shrink(data)


def shrink(data: bytes) -> ImageInput:
    """The image as JPEG or PNG, long side at most 1024 and short side at most 768 (api.md), either way up.

    The web app already sends such frames (landscape or portrait), so a frame that fits is passed through untouched;
    a larger one is scaled down into 1024 x 768, or 768 x 1024 when it is portrait. The same rule as in
    ``app/assess/frames.py``. Raises ``BeatCheckError`` (``bad_input``) for data that is not a JPEG or PNG picture.
    """
    media_type = _sniff(data)
    if media_type is None:
        raise BeatCheckError(AiErrorCode.bad_input, "a frame is neither a JPEG nor a PNG image")
    try:
        with Image.open(io.BytesIO(data)) as image:
            if max(image.width, image.height) <= MAX_LONG_SIDE and min(image.width, image.height) <= MAX_SHORT_SIDE:
                return ImageInput.from_bytes(data, media_type)
            scaled = image.convert("RGB")
            scaled.thumbnail(
                (MAX_LONG_SIDE, MAX_SHORT_SIDE) if image.width >= image.height else (MAX_SHORT_SIDE, MAX_LONG_SIDE)
            )
            buffer = io.BytesIO()
            scaled.save(buffer, format="JPEG", quality=JPEG_QUALITY)
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise BeatCheckError(AiErrorCode.bad_input, "a frame cannot be decoded as an image") from error
    return ImageInput.from_bytes(buffer.getvalue(), "image/jpeg")


def _sniff(data: bytes) -> MediaType | None:
    if data.startswith(_PNG_MAGIC):
        return "image/png"
    if data.startswith(_JPEG_MAGIC):
        return "image/jpeg"
    return None
