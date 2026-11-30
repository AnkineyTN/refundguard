"""Complaint classification for every item of a request (task A2; docs/contracts/ai.md sections 3 and 4).

``classify(input, runner)`` makes one call to the model for all items and returns a ``ClassifyResult``; a wrong or
missing answer gives the fallback (every item group (a)) and never an exception.
"""

from app.classify.model_output import ClassifyItemOutput, ClassifyModelOutput
from app.classify.prompt import PROMPT_VERSION
from app.classify.rules import result_violations
from app.classify.service import classify

__all__ = ["PROMPT_VERSION", "ClassifyItemOutput", "ClassifyModelOutput", "classify", "result_violations"]
