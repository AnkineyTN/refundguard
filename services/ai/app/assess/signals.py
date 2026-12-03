"""The six signals: two decided by code, four from the model's observations mapped to a status by code."""

from __future__ import annotations

from collections.abc import Collection

from app.assess.integrity import ChallengeFacts, IntegrityFacts
from app.assess.observations import Answer, ObservedRef, ObservedSignal
from app.assess.scoring import WEIGHTS_PCT
from app.assess.text import clean, limit_sentences
from app.schemas.generated import GridRef, ImageSlot, Signal, SignalKey, SignalStatus

NO_EXPLANATION = "Mô hình không nêu thêm chi tiết."
NO_IMAGES = "Chưa có ảnh chụp nào để đối chiếu."
ONE_IMAGE = "Mới có một ảnh chụp nên chưa so được giữa các nhịp."
NO_DAMAGE_IN_CLAIM = "Khiếu nại này không nói về vết hỏng nên không có vết hỏng để so."


def _numbers(indexes: list[int]) -> str:
    return ", ".join(str(i) for i in indexes)


def challenge_signal(facts: ChallengeFacts) -> Signal:
    """Fail when a beat other than an angle beat has no passing attempt; unclear when only angle beats failed.

    A failed angle beat (rotate, or extra with the ``rotate`` param) is hard to judge on round things, so it only
    lowers the signal to ``unclear`` and does not bring the ``challenge_failed`` hard rule.
    """
    if facts.failed:
        not_passed = sorted(facts.failed_beats + facts.angle_failed_beats)
        passed = facts.total_beats - len(not_passed)
        text = f"Nhịp {_numbers(not_passed)} không đạt. Có {passed}/{facts.total_beats} nhịp đạt."
        status = SignalStatus.fail
    elif facts.angle_only:
        text = f"Nhịp {_numbers(facts.angle_failed_beats)} (đổi góc) chưa đạt; với đồ tròn, góc chụp khó phân biệt."
        status = SignalStatus.unclear
    else:
        text = f"Cả {facts.total_beats} nhịp đều đạt."
        if facts.retaken_beats:
            text += f" Nhịp {_numbers(facts.retaken_beats)} đạt ở lần chụp lại."
        status = SignalStatus.pass_
    return _signal(SignalKey.challenge_compliance, status, text, [])


def integrity_signal(facts: IntegrityFacts) -> Signal:
    """Fail on a virtual camera or a visible screen or print; unclear on the soft flags; pass otherwise."""
    if facts.virtual_camera and facts.screen_seen:
        return _signal(
            SignalKey.capture_integrity,
            SignalStatus.fail,
            "Nhãn camera thuộc phần mềm camera ảo. Ảnh còn có dấu hiệu chụp lại từ màn hình hoặc ảnh in.",
            [],
        )
    if facts.virtual_camera:
        return _signal(SignalKey.capture_integrity, SignalStatus.fail, "Nhãn camera thuộc phần mềm camera ảo.", [])
    if facts.screen_seen:
        return _signal(
            SignalKey.capture_integrity,
            SignalStatus.fail,
            "Ảnh có dấu hiệu chụp lại từ màn hình hoặc ảnh in.",
            [],
        )
    if facts.unclear:
        return _signal(
            SignalKey.capture_integrity,
            SignalStatus.unclear,
            f"Phiên chụp có điểm cần xem lại: {'; '.join(facts.reasons)}.",
            [],
        )
    return _signal(
        SignalKey.capture_integrity,
        SignalStatus.pass_,
        "Nhãn camera không thuộc danh sách camera ảo và không thấy viền màn hình hay ảnh in trong ảnh chụp.",
        [],
    )


def status_of(answer: Answer, *, invert: bool = False) -> SignalStatus:
    """``yes`` is a pass and ``no`` a fail, swapped when ``invert``; ``unclear`` stays ``unclear``."""
    if answer == Answer.unclear:
        return SignalStatus.unclear
    positive = (answer == Answer.yes) != invert
    return SignalStatus.pass_ if positive else SignalStatus.fail


def observed_signal(
    key: SignalKey, observed: ObservedSignal | None, sent_slots: Collection[ImageSlot], *, invert: bool = False
) -> Signal:
    """A model signal. ``invert`` is for group (b) ``reference_match``: a difference from the reference supports the claim."""
    if observed is None:
        return _signal(key, SignalStatus.unclear, NO_IMAGES, [])
    text = limit_sentences(observed.explanation_vi) or NO_EXPLANATION
    return _signal(key, status_of(observed.answer, invert=invert), text, _usable_refs(observed.grid_refs, sent_slots))


def not_applicable_signal(key: SignalKey, reason: str) -> Signal:
    return _signal(key, SignalStatus.not_applicable, reason, [])


MAX_GRID_REFS = 6


def _usable_refs(refs: list[ObservedRef], sent_slots: Collection[ImageSlot]) -> list[GridRef]:
    """Only references to images that were sent, each cell once, at most ``MAX_GRID_REFS``."""
    seen: set[tuple[ImageSlot, str]] = set()
    out: list[GridRef] = []
    for ref in refs:
        pair = (ref.image, ref.cell.value)
        if ref.image in sent_slots and pair not in seen:
            seen.add(pair)
            out.append(GridRef(image=ref.image, cell=ref.cell.value))
    return out[:MAX_GRID_REFS]


def _signal(key: SignalKey, status: SignalStatus, explanation: str, refs: list[GridRef]) -> Signal:
    return Signal(
        key=key,
        status=status,
        weight_pct=WEIGHTS_PCT[key],
        explanation_vi=limit_sentences(clean(explanation)) or NO_EXPLANATION,
        grid_refs=refs,
    )
