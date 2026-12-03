"""``assess``: the verdict of one item of group (a) or (b) (docs/contracts/ai.md section 6).

The model looks at the photos and answers a few questions. Code does the rest: the challenge and integrity
signals, the status of every signal, the score, the label, the hard rules, the suggested action and the replies.
"""

from __future__ import annotations

from pydantic import ValidationError

from app.assess.errors import AssessError
from app.assess.frames import FrameReader, SelectedImage, collect_images
from app.assess.integrity import challenge_facts, integrity_facts
from app.assess.observations import Answer, AssessObservations
from app.assess.prompt import PROMPT_VERSION, SYSTEM, build_user_text
from app.assess.replies import reply_drafts
from app.assess.scoring import SCORING_VERSION, decide_label, suggested_action, trust_score
from app.assess.signals import (
    NO_DAMAGE_IN_CLAIM,
    ONE_IMAGE,
    challenge_signal,
    integrity_signal,
    not_applicable_signal,
    observed_signal,
)
from app.assess.text import limit_sentences
from app.llm.errors import LLMError
from app.llm.runner import LLMRunner
from app.llm.types import ImageInput
from app.schemas.generated import (
    AiErrorCode,
    AssessInput,
    BeatRole,
    ComplaintGroup,
    EvidenceImage,
    HardRule,
    HardRuleCode,
    LlmTask,
    LlmUsage,
    Signal,
    SignalKey,
    Verdict,
)

NO_FRAMES_SUMMARY = "Chưa có khung hình nào được chụp cho sản phẩm này nên chưa thẩm định được."
NO_MODEL_SUMMARY = "Mô hình không mô tả thêm về ảnh chụp."
MAX_SUMMARY_CHARS = 400
MAX_DAMAGE_CHARS = 300

CLAIM_MUST_PASS_GROUPS = frozenset({ComplaintGroup.physical_damage, ComplaintGroup.wrong_item})
"""Groups whose label needs ``claim_match``: ``trusted`` needs ``pass`` and ``fail`` is ``suspected_fake`` (F8)."""

HARD_RULE_MESSAGES: dict[HardRuleCode, str] = {
    HardRuleCode.challenge_failed: "Có nhịp thử thách không đạt sau cả hai lần chụp.",
    HardRuleCode.virtual_camera: "Nhãn camera thuộc phần mềm camera ảo.",
    HardRuleCode.screen_detected: "Ảnh có dấu hiệu chụp lại từ màn hình hoặc ảnh in.",
    HardRuleCode.duplicate_unit: "Ảnh cận cảnh có vẻ cùng một vật với một đơn vị khác của sản phẩm này.",
}


def assess(assess_input: AssessInput, runner: LLMRunner, *, images: FrameReader) -> Verdict:
    """The verdict of one item. Raises ``AssessError`` (with the usage of every model attempt) on any failure."""
    selected, captured = collect_images(assess_input, images)

    observations: AssessObservations | None = None
    usages: list[LlmUsage] = []
    if captured > 0:
        try:
            result = runner.run(
                task=LlmTask.assess,
                output_model=AssessObservations,
                system=SYSTEM,
                user_text=build_user_text(assess_input, selected),
                images=[ImageInput.from_bytes(image.jpeg) for image in selected],
                tier=assess_input.tier,
            )
        except LLMError as error:
            raise AssessError(error.code, error.message, error.usages) from error
        observations = result.output
        usages = result.usages

    try:
        return _build_verdict(assess_input, selected, captured, observations, usages)
    except ValidationError as error:
        raise AssessError(
            AiErrorCode.internal_error, f"the verdict is not valid: {error.error_count()} errors", usages
        ) from error


def _build_verdict(
    assess_input: AssessInput,
    selected: list[SelectedImage],
    captured: int,
    observations: AssessObservations | None,
    usages: list[LlmUsage],
) -> Verdict:
    sent_slots = {image.slot for image in selected}
    is_wrong_item = assess_input.group == ComplaintGroup.wrong_item

    challenge = challenge_facts(assess_input.beats)
    integrity = integrity_facts(
        assess_input.beats, model_screen_visible=observations is not None and observations.screen_or_print_visible
    )

    if captured == 1:
        same_object = not_applicable_signal(SignalKey.same_object, ONE_IMAGE)
    else:
        # With no captured image the model was not called and ``observed_signal`` gives ``unclear``.
        same_object = observed_signal(
            SignalKey.same_object, observations.same_object if observations else None, sent_slots
        )
    if is_wrong_item:
        damage = not_applicable_signal(SignalKey.damage_consistency, NO_DAMAGE_IN_CLAIM)
    else:
        damage = observed_signal(
            SignalKey.damage_consistency, observations.damage_consistency if observations else None, sent_slots
        )
    reference = observed_signal(
        SignalKey.reference_match,
        observations.reference_match if observations else None,
        sent_slots,
        invert=is_wrong_item,
    )
    claim = observed_signal(SignalKey.claim_match, observations.claim_match if observations else None, sent_slots)

    signals: list[Signal] = [
        challenge_signal(challenge),
        same_object,
        damage,
        reference,
        claim,
        integrity_signal(integrity),
    ]

    codes: list[HardRuleCode] = []
    if challenge.failed:
        codes.append(HardRuleCode.challenge_failed)
    if integrity.virtual_camera:
        codes.append(HardRuleCode.virtual_camera)
    if integrity.screen_seen:
        codes.append(HardRuleCode.screen_detected)
    sibling_sent = bool(assess_input.sibling_closeup_keys)
    if (
        sibling_sent
        and observations is not None
        and observations.same_unit_as_sibling is not None
        and observations.same_unit_as_sibling.answer == Answer.yes
    ):
        codes.append(HardRuleCode.duplicate_unit)

    statuses = {signal.key: signal.status for signal in signals}
    score = trust_score(statuses)
    label = decide_label(
        score,
        statuses,
        frozenset(codes),
        wrong_item=is_wrong_item,
        has_frames=captured > 0,
        screen_by_both=integrity.screen_by_model and integrity.screen_by_beats,
        claim_must_pass=assess_input.group in CLAIM_MUST_PASS_GROUPS,
        after_extra=any(beat.role == BeatRole.extra for beat in assess_input.beats),
    )

    if observations is not None:
        summary = limit_sentences(observations.summary_vi, max_chars=MAX_SUMMARY_CHARS) or NO_MODEL_SUMMARY
        damage_text = limit_sentences(observations.damage_description_vi or "", max_chars=MAX_DAMAGE_CHARS) or None
    else:
        summary = NO_FRAMES_SUMMARY
        damage_text = None

    return Verdict(
        schema_version="1.0",
        request_id=assess_input.request_id,
        item_id=assess_input.item_id,
        label=label,
        trust_score=score,
        signals=signals,
        hard_rules=[HardRule(code=code, message_vi=HARD_RULE_MESSAGES[code]) for code in codes],
        suggested_action=suggested_action(label),
        summary_vi=summary,
        damage_description_vi=damage_text,
        evidence_images=[EvidenceImage(slot=image.slot, s3_key=image.s3_key) for image in selected],
        reply_drafts=reply_drafts(assess_input.item_label, assess_input.order_code),
        model_tier=assess_input.tier,
        scoring_version=SCORING_VERSION,
        prompt_version=PROMPT_VERSION,
        llm_usage=usages,
    )
