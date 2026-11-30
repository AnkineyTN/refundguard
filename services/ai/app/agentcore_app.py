"""The AI function on AgentCore Runtime (docs/contracts/infra.md section 8).

``BedrockAgentCoreApp`` answers what the Runtime needs: HTTP on port 8080, ``POST /invocations`` and
``GET /ping``. The entrypoint shares its start-up and its ``handle`` with the Lambda handler, so both paths give the
same answer to the same payload. Only this file imports ``bedrock_agentcore``, and only the ``agentcore`` group of
``pyproject.toml`` installs it (the Lambda package does not carry it).

Run it locally with ``uv run --group agentcore python -m app.agentcore_app``.
"""

from __future__ import annotations

from typing import Any

from bedrock_agentcore.runtime import BedrockAgentCoreApp

from app.entrypoint import serve

app = BedrockAgentCoreApp()


@app.entrypoint
def invoke(payload: Any) -> dict[str, Any]:
    """One invocation: the payload is the request of ``ai.md`` section 2."""
    return serve(payload)


if __name__ == "__main__":
    app.run()
