"""The seller's assistant (docs/contracts/api.md section 5, endpoint 32).

The route starts with `require_seller(request)` and passes the `shop_id` it returns on; a shop id is never read from
the body, the query or the URL.
"""

from __future__ import annotations

from app import assistant
from app.gateway import Request, Response
from app.router import Router
from app.schemas.generated import AssistantRequest
from app.session import require_seller

router = Router()


@router.post("/api/seller/assistant")
def ask(request: Request) -> Response:
    """Endpoint 32: one question to the assistant. 400 `validation_failed`, 429 `rate_limited`, 502 `ai_unavailable`,
    503 `daily_cap_reached`."""
    shop_id = require_seller(request)
    body = request.parse_body(AssistantRequest)
    return Response.json(assistant.ask(shop_id, body))
