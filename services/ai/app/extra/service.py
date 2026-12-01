"""extra_beat(): pick the extra beat of one item whose verdict is ``need_more_evidence`` (task A7a2).

Code decides everything here (AGENTS.md rules 3 and 4): which signal is the weakest, which template answers it and
which random parameters come up, drawn from ``secrets`` unless a test passes a seeded generator. No model is
called, so ``llm_usage`` is always empty. The steps and their order are those of ``docs/contracts/ai.md``
section 6a:

1. a label other than ``need_more_evidence``: ``label_not_eligible``;
2. any hard rule: ``hard_rule`` (more photos cannot change the label, the re-assessment sees the old beats too);
3. no signal that is ``fail`` or ``unclear``: ``no_weak_signal``;
4. no ``extra`` template for the weakest signal (``challenge_compliance``, ``capture_integrity``): ``no_template``;
5. otherwise ``ok`` with a beat of ``role: extra``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.challenge import ChallengeItem, build_beat, extra_template, load_catalog
from app.extra.errors import ExtraBeatError
from app.schemas.generated import (
    BeatCatalog,
    ChallengeBeat,
    ComplaintGroup,
    ExtraBeatInput,
    ExtraBeatReason,
    ExtraBeatResult,
    Signal,
    SignalKey,
    SignalStatus,
    Verdict,
    VerdictLabel,
)

if TYPE_CHECKING:
    import random

_LOSS_FACTOR: dict[SignalStatus, int] = {SignalStatus.fail: 2, SignalStatus.unclear: 1}
"""Points lost, in half weights: a ``fail`` loses the whole weight (x2), an ``unclear`` half of it (x1)."""
_SIGNAL_ORDER = {key: position for position, key in enumerate(SignalKey)}
"""The order of the signal table of ``ai.md`` section 6: ``challenge_compliance`` first, ``capture_integrity`` last."""


def weakest_signal(verdict: Verdict) -> SignalKey | None:
    """The ``fail`` or ``unclear`` signal that loses the most points; ``None`` when there is none.

    Loss is ``weight_pct`` x 2 for ``fail`` and x 1 for ``unclear`` (whole numbers, so 0.5 needs no float). A tie
    goes to ``fail``, then to the signal that comes first in the table of 6 signals.
    """
    weak: list[Signal] = [signal for signal in verdict.signals if signal.status in _LOSS_FACTOR]
    if not weak:
        return None
    best = min(
        weak,
        key=lambda s: (
            -s.weight_pct * _LOSS_FACTOR[s.status],
            s.status is not SignalStatus.fail,
            _SIGNAL_ORDER[s.key],
        ),
    )
    return best.key


def extra_beat(
    extra_input: ExtraBeatInput,
    *,
    catalog: BeatCatalog | None = None,
    rng: random.Random | None = None,
) -> ExtraBeatResult:
    """The extra beat for one item, or the reason there is none. ``catalog`` defaults to ``catalog.json``.

    Raises ``ExtraBeatError`` (``bad_input``) for a group (c) item or a verdict that belongs to another item.
    """
    # ``ExtraBeatGroup`` has no ``not_verifiable``, so a group (c) item only reaches here from code that skipped validation.
    group = ComplaintGroup(extra_input.group.value)
    if group is ComplaintGroup.not_verifiable:
        raise ExtraBeatError("an item of group not_verifiable has no beats, so no extra beat")
    if extra_input.verdict.item_id != extra_input.item_id:
        raise ExtraBeatError("the verdict belongs to another item")
    used_catalog = catalog if catalog is not None else load_catalog()
    verdict = extra_input.verdict

    def answer(
        reason: ExtraBeatReason, target: SignalKey | None = None, beat: ChallengeBeat | None = None
    ) -> ExtraBeatResult:
        return ExtraBeatResult(
            schema_version="1.0",
            item_id=extra_input.item_id,
            catalog_version=used_catalog.catalog_version,
            reason=reason,
            target_signal=target,
            beat=beat,
            llm_usage=[],
        )

    if verdict.label is not VerdictLabel.need_more_evidence:
        return answer(ExtraBeatReason.label_not_eligible)
    if verdict.hard_rules:
        return answer(ExtraBeatReason.hard_rule)
    target = weakest_signal(verdict)
    if target is None:
        return answer(ExtraBeatReason.no_weak_signal)
    template = extra_template(used_catalog, target, extra_input.wrong_item_kind)
    if template is None:
        return answer(ExtraBeatReason.no_template, target)

    item = ChallengeItem(
        item_id=extra_input.item_id,
        item_label=extra_input.item_label,
        group=group,
        wrong_item_kind=extra_input.wrong_item_kind,
        damage_location_vi=extra_input.damage_location_vi,
    )
    beat = build_beat(extra_input.index, template, item, catalog=used_catalog, rng=rng)
    return answer(ExtraBeatReason.ok, target, beat)
