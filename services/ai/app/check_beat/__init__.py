"""Check of one attempt at a beat (task A3; docs/contracts/ai.md section 5).

``check_beat(input, runner, images=reader)`` asks the model for observations and lets code decide the outcome,
the hint and the best frame. A model error is raised as ``BeatCheckError``, with its code and usage.
"""

from app.check_beat.errors import BeatCheckError
from app.check_beat.frames import FrameReader
from app.check_beat.prompt import PROMPT_VERSION
from app.check_beat.service import check_beat

__all__ = ["PROMPT_VERSION", "BeatCheckError", "FrameReader", "check_beat"]
