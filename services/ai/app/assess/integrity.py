"""Capture integrity and challenge compliance, decided by code from what the API recorded.

The model contributes one thing here: ``screen_or_print_visible``. Everything else is read from the attempts
(outcome, ``capture_meta``, server times). Thresholds are listed in ``docs/contracts/ai.md`` section 6.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.schemas.generated import AssessAttempt, AssessBeat, BeatAttemptOutcome, BeatRole

# Camera labels that name a virtual camera or a phone-as-webcam app. Fixed in code, matched on lower-case text.
VIRTUAL_CAMERA_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\bobs\b",
        r"\bmanycam\b",
        r"\bxsplit\b",
        r"\bsplitcam\b",
        r"\bsnap camera\b",
        r"\bcamo\b",
        r"\bndi\b",
        r"\bdroidcam\b",
        r"\biriun\b",
        r"\bepoccam\b",
        r"\bvcam\b",
        r"\bmmhmm\b",
        r"\bstreamlabs\b",
        r"\bwebcamoid\b",
        r"\bv4l2loopback\b",
        r"\bunity video capture\b",
        r"\bvirtual[\s_-]*(?:web)?cam(?:era)?\b",
    )
)

LATE_ATTEMPTS_UNCLEAR = 2
"""Two or more late attempts in the item's beats make the session unclear."""
HIDDEN_COUNT_UNCLEAR = 2
"""The page left the foreground this many times (summed over attempts) or more: unclear."""
CLOCK_SKEW_UNCLEAR_S = 60.0
"""A device clock this far from the server clock (seen at ``beat_shown_at_client``): unclear."""


def is_virtual_camera(label: str) -> bool:
    return any(pattern.search(label) for pattern in VIRTUAL_CAMERA_PATTERNS)


def beat_passed(beat: AssessBeat) -> bool:
    return any(attempt.outcome == BeatAttemptOutcome.pass_ for attempt in beat.attempts)


def is_angle_beat(beat: AssessBeat) -> bool:
    """A beat that changes the angle: role ``rotate``, or an ``extra`` beat with a ``rotate`` param on any attempt."""
    if beat.role == BeatRole.rotate:
        return True
    return beat.role == BeatRole.extra and any(attempt.params.rotate is not None for attempt in beat.attempts)


@dataclass(frozen=True)
class ChallengeFacts:
    total_beats: int
    failed_beats: list[int]
    """Indexes of the beats with no passing attempt, angle beats excluded: these keep the hard rule."""
    retaken_beats: list[int]
    """Indexes of the beats that passed only on the second attempt."""
    angle_failed_beats: list[int] = field(default_factory=list)
    """Indexes of the angle beats with no passing attempt: they lower the signal to unclear, no hard rule."""

    @property
    def failed(self) -> bool:
        """Some beat other than an angle beat failed: the signal fails and ``challenge_failed`` applies."""
        return bool(self.failed_beats)

    @property
    def angle_only(self) -> bool:
        """Only angle beats failed."""
        return bool(self.angle_failed_beats) and not self.failed_beats


def challenge_facts(beats: list[AssessBeat]) -> ChallengeFacts:
    failed: list[int] = []
    angle_failed: list[int] = []
    retaken: list[int] = []
    for beat in sorted(beats, key=lambda b: b.index):
        if not beat_passed(beat):
            (angle_failed if is_angle_beat(beat) else failed).append(beat.index)
        elif not any(a.attempt == 1 and a.outcome == BeatAttemptOutcome.pass_ for a in beat.attempts):
            retaken.append(beat.index)
    return ChallengeFacts(len(beats), failed, retaken, angle_failed)


@dataclass(frozen=True)
class IntegrityFacts:
    virtual_camera: bool = False
    screen_seen: bool = False
    late_attempts: int = 0
    hidden_count: int = 0
    camera_restarted: bool = False
    max_clock_skew_s: float = 0.0
    missing_meta: bool = False
    reasons: list[str] = field(default_factory=list)
    """Why the signal is unclear, as short Vietnamese phrases (empty when fail or pass)."""

    @property
    def unclear(self) -> bool:
        return bool(self.reasons)


def _attempts(beats: list[AssessBeat]) -> list[AssessAttempt]:
    return [attempt for beat in beats for attempt in beat.attempts]


def clock_skew_s(attempt: AssessAttempt) -> float:
    """Seconds between the server's ``issued_at`` and the device's ``beat_shown_at_client`` (absolute)."""
    if attempt.capture_meta is None:
        return 0.0
    return abs((attempt.capture_meta.beat_shown_at_client - attempt.issued_at).total_seconds())


def integrity_facts(beats: list[AssessBeat], *, model_screen_visible: bool) -> IntegrityFacts:
    attempts = _attempts(beats)
    virtual = any(a.capture_meta is not None and is_virtual_camera(a.capture_meta.camera_label) for a in attempts)
    late = sum(1 for a in attempts if a.outcome == BeatAttemptOutcome.late)
    hidden = sum(a.capture_meta.hidden_count for a in attempts if a.capture_meta is not None)
    restarted = any(a.capture_meta is not None and a.capture_meta.camera_restarted for a in attempts)
    skew = max((clock_skew_s(a) for a in attempts), default=0.0)
    # An attempt that sent frames must have capture_meta. A late attempt has neither.
    missing = any(a.frame_keys and a.capture_meta is None for a in attempts)
    # The beat checks look at the frames of the attempt too; one that saw a screen counts as seen.
    screen = model_screen_visible or any(
        a.check is not None and a.check.observations.screen_or_print_visible for a in attempts if a.frame_keys
    )
    reasons: list[str] = []
    if late >= LATE_ATTEMPTS_UNCLEAR:
        reasons.append(f"{late} lần chụp quá giờ")
    if hidden >= HIDDEN_COUNT_UNCLEAR:
        reasons.append(f"rời khỏi trang {hidden} lần")
    if restarted:
        reasons.append("bật lại camera giữa chừng")
    if skew > CLOCK_SKEW_UNCLEAR_S:
        reasons.append(f"đồng hồ máy lệch {round(skew)} giây so với server")
    if missing:
        reasons.append("thiếu dữ liệu phiên chụp")
    return IntegrityFacts(
        virtual_camera=virtual,
        screen_seen=screen,
        late_attempts=late,
        hidden_count=hidden,
        camera_restarted=restarted,
        max_clock_skew_s=skew,
        missing_meta=missing,
        reasons=reasons,
    )
