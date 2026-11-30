"""The AI function on AgentCore Runtime (`AI_RUNTIME=agentcore`; docs/contracts/ai.md section 1, infra.md section 8).

`AgentCoreAiClient` sends the same envelope as `LambdaAiClient` (`ai.md` section 2), with `InvokeAgentRuntime` to
`AI_AGENT_RUNTIME_ARN` instead of `lambda:Invoke`. The answer is the result model, or an `AiErrorResponse`; a failed
call, a non-200 status, a payload that is not JSON of the expected type all raise `AiUnavailable`, and the message
holds the kind of failure only (a request or an answer can quote complaint text or S3 keys).

Each call gets its own `runtimeSessionId`: the AI function keeps no state (`ai.md` section 1), so no two calls share
a microVM session by accident. The client does not retry, for the same reason as the Lambda one: a second try after a
timeout could be paid for twice.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from pydantic import BaseModel

from app.ai_client import AiUnavailable, LambdaAiClient
from app.config import ConfigError
from app.schemas.contract_json import to_contract_json

OK_STATUS = 200


class AgentCoreAiClient(LambdaAiClient):
    """`InvokeAgentRuntime` to one runtime ARN. `classify`, `check_beat` and `assess` are those of `LambdaAiClient`."""

    def __init__(self, runtime_arn: str, client: Any) -> None:
        if not runtime_arn:
            raise ConfigError("AI_AGENT_RUNTIME_ARN is required when AI_RUNTIME=agentcore")
        super().__init__(runtime_arn, client)
        self._runtime_arn = runtime_arn

    def _invoke(self, request: BaseModel) -> dict[str, Any]:
        payload = json.dumps(to_contract_json(request), ensure_ascii=False).encode("utf-8")
        try:
            response = self._client.invoke_agent_runtime(
                agentRuntimeArn=self._runtime_arn,
                runtimeSessionId=str(uuid.uuid4()),  # 36 characters; the API needs at least 33
                contentType="application/json",
                accept="application/json",
                payload=payload,
            )
            status = response.get("statusCode", OK_STATUS)
            if status != OK_STATUS:
                raise AiUnavailable(f"the AI runtime answered with status {status}")
            raw = response["response"].read()
        except (BotoCoreError, ClientError) as error:
            raise AiUnavailable(f"the AI runtime could not be invoked ({type(error).__name__})") from None
        except (KeyError, AttributeError):
            raise AiUnavailable("the AI runtime gave no payload") from None
        try:
            answer = json.loads(raw)
        except ValueError:
            raise AiUnavailable("the AI runtime did not answer with JSON") from None
        if not isinstance(answer, dict):
            raise AiUnavailable("the AI runtime did not answer with an object")
        return answer
