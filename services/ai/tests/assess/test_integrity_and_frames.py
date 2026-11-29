"""Thresholds of the integrity signal, and which frame of each beat is sent."""

from __future__ import annotations

from typing import Any

import pytest

from app.assess.frames import choose_frame, choose_frames
from app.assess.integrity import challenge_facts, integrity_facts
from app.schemas.generated import ImageSlot, SignalKey, SignalStatus
from tests.assess.helpers import beat_of, fail_beat, make_input, observations, run_assess, set_meta


def _integrity(*mutations: Any, screen: bool = False) -> Any:
    inp = make_input(*mutations)
    return integrity_facts(inp.beats, model_screen_visible=screen)


def test_the_documented_session_is_clean() -> None:
    facts = _integrity()
    assert facts.late_attempts == 1  # one late attempt is not enough to doubt the session
    assert not facts.virtual_camera and not facts.screen_seen and not facts.unclear


@pytest.mark.parametrize(
    ("mutation", "reason_part"),
    [
        (fail_beat("rotate", "late"), "2 lần chụp quá giờ"),
        (set_meta(hidden_count=1), "rời khỏi trang"),
        (set_meta(camera_restarted=True), "bật lại camera"),
    ],
    ids=["two-late", "hidden", "restarted"],
)
def test_soft_flags_make_the_signal_unclear_not_failed(mutation: Any, reason_part: str) -> None:
    facts = _integrity(mutation)
    assert facts.unclear
    assert any(reason_part in reason for reason in facts.reasons)
    verdict, _, _ = run_assess(make_input(mutation), observations())
    integrity = next(s for s in verdict.signals if s.key == SignalKey.capture_integrity)
    assert integrity.status == SignalStatus.unclear
    assert reason_part in integrity.explanation_vi


def test_one_hidden_event_alone_is_tolerated() -> None:
    def one_hidden(raw: dict[str, Any]) -> None:
        beat_of(raw, "closeup")["attempts"][0]["capture_meta"]["hidden_count"] = 1

    assert not _integrity(one_hidden).unclear


@pytest.mark.parametrize(
    ("offset", "unclear"),
    [("08:00:40.000Z", False), ("08:01:30.000Z", False), ("08:01:41.000Z", True), ("07:58:00.000Z", True)],
)
def test_clock_skew_over_60_seconds_is_unclear(offset: str, unclear: bool) -> None:
    def skew(raw: dict[str, Any]) -> None:
        beat_of(raw, "overview")["attempts"][0]["capture_meta"]["beat_shown_at_client"] = f"2026-11-29T{offset}"

    facts = _integrity(skew)
    assert facts.unclear is unclear
    if unclear:
        assert facts.max_clock_skew_s > 60


def test_an_attempt_with_frames_but_no_capture_meta_is_unclear() -> None:
    def no_meta(raw: dict[str, Any]) -> None:
        beat_of(raw, "closeup")["attempts"][0]["capture_meta"] = None

    facts = _integrity(no_meta)
    assert facts.missing_meta and facts.unclear


def test_challenge_facts_count_retakes_and_failures() -> None:
    clean = challenge_facts(make_input().beats)
    assert (clean.total_beats, clean.failed_beats, clean.retaken_beats) == (3, [], [1, 3])
    failed = challenge_facts(make_input(fail_beat("closeup")).beats)
    assert failed.failed_beats == [2] and failed.failed


def test_the_challenge_signal_names_the_beats() -> None:
    verdict, _, _ = run_assess(make_input(), observations())
    signal = next(s for s in verdict.signals if s.key == SignalKey.challenge_compliance)
    assert signal.explanation_vi == "Cả 3 nhịp đều đạt. Nhịp 1, 3 đạt ở lần chụp lại."
    failed, _, _ = run_assess(make_input(fail_beat("closeup")), observations())
    signal = next(s for s in failed.signals if s.key == SignalKey.challenge_compliance)
    assert signal.status == SignalStatus.fail
    assert signal.explanation_vi == "Nhịp 2 không đạt. Có 2/3 nhịp đạt."


# ---------------------------------------------------------------- frame choice


def test_the_best_frame_of_the_passing_attempt_is_chosen() -> None:
    inp = make_input()
    chosen = {frame.slot: frame.s3_key.rsplit("/", 1)[1] for frame in choose_frames(inp)}
    assert chosen == {
        ImageSlot.overview: "b1-a2-f1.jpg",  # attempt 2 passed, its check says frame 1
        ImageSlot.closeup: "b2-a1-f2.jpg",
        ImageSlot.rotate: "b3-a2-f0.jpg",  # attempt 1 was late and has no frames
    }


def test_the_middle_frame_is_used_without_a_check_or_a_best_index() -> None:
    def no_check(raw: dict[str, Any]) -> None:
        beat_of(raw, "closeup")["attempts"][0]["check"] = None

    def no_best(raw: dict[str, Any]) -> None:
        beat_of(raw, "overview")["attempts"][1]["check"]["best_frame_index"] = None

    inp = make_input(no_check, no_best)
    keys = {frame.slot: frame.s3_key.rsplit("/", 1)[1] for frame in choose_frames(inp)}
    assert keys[ImageSlot.closeup] == "b2-a1-f1.jpg"
    assert keys[ImageSlot.overview] == "b1-a2-f1.jpg"


def test_a_beat_that_never_passed_sends_its_last_attempt_with_frames() -> None:
    inp = make_input(fail_beat("overview"))
    frame = choose_frame(next(b for b in inp.beats if b.role.value == "overview"))
    assert frame is not None
    assert frame.attempt.attempt == 2


def test_a_beat_with_only_late_attempts_sends_nothing() -> None:
    inp = make_input(fail_beat("rotate", "late"))
    assert choose_frame(next(b for b in inp.beats if b.role.value == "rotate")) is None
    assert [f.slot for f in choose_frames(inp)] == [ImageSlot.overview, ImageSlot.closeup]
