"""The extra beat (P1, task A7a2; docs/contracts/ai.md section 6a): code picks the weakest signal and a template."""

from app.extra.errors import ExtraBeatError
from app.extra.service import extra_beat, weakest_signal

__all__ = ["ExtraBeatError", "extra_beat", "weakest_signal"]
