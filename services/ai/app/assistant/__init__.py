"""The seller assistant: one model round per call (task B6a2; docs/contracts/ai.md section 6b).

``assistant(turn, runner)`` makes one call to the fast model and returns an ``AssistantStep``.
"""

from app.assistant.errors import AssistantError
from app.assistant.model_output import AssistantFinalOutput, AssistantModelOutput
from app.assistant.prompt import PROMPT_VERSION
from app.assistant.service import assistant

__all__ = ["PROMPT_VERSION", "AssistantError", "AssistantFinalOutput", "AssistantModelOutput", "assistant"]
