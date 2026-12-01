"""assistant(): one round of the seller assistant (task B6a2; docs/contracts/ai.md section 6b).

One call to the fast model reads the question, the history and the results of the tools that already ran, and
returns an ``AssistantStep``: a request for tool calls, or the answer with the request ids it cites. The loop and
the tools live in the API; this package reads no table and no image.

Like ``check_beat``, a model error is raised (``AssistantError``) with the usage of every attempt.
"""

from __future__ import annotations

from app.assistant.errors import AssistantError
from app.assistant.model_output import AssistantFinalOutput, AssistantModelOutput
from app.assistant.prompt import build_system_prompt, build_user_text
from app.llm.errors import LLMError
from app.llm.runner import LLMRunner
from app.schemas.generated import AssistantStep, AssistantTurnInput, LlmTask


def assistant(turn: AssistantTurnInput, runner: LLMRunner) -> AssistantStep:
    """Run one round. Raises ``AssistantError`` (code and usages of the model error) when the model fails."""
    output_model: type[AssistantModelOutput] = AssistantFinalOutput if turn.rounds_left == 0 else AssistantModelOutput
    try:
        answer = runner.run(
            task=LlmTask.assistant,
            output_model=output_model,
            system=build_system_prompt(),
            user_text=build_user_text(turn),
        )
    except LLMError as error:
        raise AssistantError(error.code, error.message, usages=error.usages) from error
    step = answer.output
    return AssistantStep(
        schema_version="1.0",
        kind=step.kind,
        calls=step.calls,
        answer_vi=step.answer_vi,
        cited_request_ids=step.cited_request_ids,
        drafts=step.drafts,
        llm_usage=answer.usages,
    )
