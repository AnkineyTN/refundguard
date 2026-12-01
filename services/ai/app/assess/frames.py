"""Pick the images of one item, draw the 4x4 grid on them and name them by ``image_slot``."""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Protocol

from PIL import Image, ImageDraw, ImageFont, UnidentifiedImageError

from app.assess.errors import AssessError
from app.schemas.generated import AiErrorCode, AssessAttempt, AssessBeat, AssessInput, BeatAttemptOutcome, ImageSlot

# api.md: a frame has a long side of at most 1024 px and a short side of at most 768 px, held either way up.
LONG_SIDE = 1024
SHORT_SIDE = 768
GRID_COLUMNS = "ABCD"
GRID_ROWS = "1234"
JPEG_QUALITY = 85

_BEAT_SLOTS: dict[str, ImageSlot] = {
    "overview": ImageSlot.overview,
    "closeup": ImageSlot.closeup,
    "rotate": ImageSlot.rotate,
    "extra": ImageSlot.extra,
}
_REFERENCE_SLOTS = (ImageSlot.reference_1, ImageSlot.reference_2, ImageSlot.reference_3)
_SIBLING_SLOTS = (ImageSlot.sibling_1, ImageSlot.sibling_2, ImageSlot.sibling_3)
_LINE_COLOR = (255, 230, 0)
_LABEL_COLOR = (255, 255, 255)
_LABEL_OUTLINE = (0, 0, 0)


class FrameReader(Protocol):
    """Reads the bytes of a stored image by its S3 key. The real S3 reader is A5's; tests pass a stub."""

    def read(self, s3_key: str) -> bytes: ...


@dataclass(frozen=True)
class SelectedImage:
    """An image sent to the model: its slot, where it is stored, and the JPEG with the grid drawn on it.

    ``instruction_vi`` is the instruction of the attempt the frame comes from (``None`` for a reference image).
    """

    slot: ImageSlot
    s3_key: str
    jpeg: bytes
    instruction_vi: str | None = None


@dataclass(frozen=True)
class ChosenFrame:
    slot: ImageSlot
    s3_key: str
    attempt: AssessAttempt


def choose_frame(beat: AssessBeat) -> ChosenFrame | None:
    """The best frame of the attempt that passed.

    ``check.best_frame_index`` when the check has one, else the middle frame. A beat that never passed still
    sends its last attempt that has frames, so the model sees what the buyer did. A beat whose attempts all
    have no frames (every try late) sends nothing.
    """
    passed = [a for a in beat.attempts if a.outcome == BeatAttemptOutcome.pass_ and a.frame_keys]
    with_frames = [a for a in beat.attempts if a.frame_keys]
    pool = passed or with_frames
    if not pool:
        return None
    attempt = pool[-1]
    keys = attempt.frame_keys
    index = len(keys) // 2
    if (
        attempt.check is not None
        and attempt.check.best_frame_index is not None
        and 0 <= attempt.check.best_frame_index < len(keys)
    ):
        index = attempt.check.best_frame_index
    return ChosenFrame(_BEAT_SLOTS[beat.role.value], keys[index], attempt)


def choose_frames(assess_input: AssessInput) -> list[ChosenFrame]:
    """One frame per beat, in the order overview, closeup, rotate, extra."""
    by_role: dict[str, AssessBeat] = {}
    for beat in assess_input.beats:
        if beat.role.value in by_role:
            raise AssessError(AiErrorCode.bad_input, f"the item has two beats with the role {beat.role.value}")
        by_role[beat.role.value] = beat
    chosen: list[ChosenFrame] = []
    for role in _BEAT_SLOTS:
        role_beat = by_role.get(role)
        frame = choose_frame(role_beat) if role_beat is not None else None
        if frame is not None:
            chosen.append(frame)
    return chosen


def collect_images(assess_input: AssessInput, reader: FrameReader) -> tuple[list[SelectedImage], int]:
    """Every image for the model, with the grid drawn: the captured frames, the reference images, then the siblings.

    Returns the images and how many of them are captured frames (the rest are references and siblings).
    Raises ``AssessError`` when an image cannot be read or decoded.
    """
    sources: list[tuple[ImageSlot, str, str | None]] = [
        (frame.slot, frame.s3_key, frame.attempt.instruction_vi) for frame in choose_frames(assess_input)
    ]
    captured = len(sources)
    sources += [
        (slot, key, None) for slot, key in zip(_REFERENCE_SLOTS, assess_input.reference_image_keys, strict=False)
    ]
    sources += [(slot, key, None) for slot, key in zip(_SIBLING_SLOTS, assess_input.sibling_closeup_keys, strict=False)]
    images = []
    for slot, key, instruction in sources:
        try:
            raw = reader.read(key)
        except Exception as error:  # the reader is A5's; any failure of it is an internal error here
            raise AssessError(
                AiErrorCode.internal_error, f"cannot read image {slot.value}: {type(error).__name__}"
            ) from error
        images.append(SelectedImage(slot, key, draw_grid(raw, slot), instruction))
    return images, captured


def draw_grid(data: bytes, slot: ImageSlot) -> bytes:
    """Shrink to fit 1024 x 768 (768 x 1024 for a portrait picture) when larger, draw a 4x4 grid with the cell
    labels A1-D4, return a JPEG."""
    try:
        with Image.open(io.BytesIO(data)) as opened:
            image = opened.convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError) as error:
        raise AssessError(AiErrorCode.internal_error, f"image {slot.value} is not a readable picture") from error
    box = (LONG_SIDE, SHORT_SIDE) if image.width >= image.height else (SHORT_SIDE, LONG_SIDE)
    image.thumbnail(box, Image.Resampling.LANCZOS)
    width, height = image.size
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=max(12, min(width, height) // 22))
    stroke = max(1, min(width, height) // 400)
    for step in range(1, 4):
        x = round(width * step / 4)
        y = round(height * step / 4)
        draw.line([(x, 0), (x, height)], fill=_LINE_COLOR, width=2)
        draw.line([(0, y), (width, y)], fill=_LINE_COLOR, width=2)
    for column, letter in enumerate(GRID_COLUMNS):
        for row, number in enumerate(GRID_ROWS):
            draw.text(
                (round(width * column / 4) + 6, round(height * row / 4) + 4),
                f"{letter}{number}",
                font=font,
                fill=_LABEL_COLOR,
                stroke_width=stroke + 1,
                stroke_fill=_LABEL_OUTLINE,
            )
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=JPEG_QUALITY)
    return out.getvalue()
