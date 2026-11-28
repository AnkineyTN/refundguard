"""GET /api/health: the service is up. It reads no table and needs no cookie."""

from __future__ import annotations

from app.config import get_settings
from app.gateway import Request, Response
from app.router import Router
from app.schemas.generated import Health

router = Router()


@router.get("/api/health")
def get_health(_request: Request) -> Response:
    return Response.json(Health(status="ok", version=get_settings().app_version))
