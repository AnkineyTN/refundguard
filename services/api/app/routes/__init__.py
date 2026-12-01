"""Route modules. Each one has a `router`; `build_router` joins them in the order they are listed."""

from __future__ import annotations

from app.router import Router
from app.routes import assistant, buyer, capture, catalog, cleanup, handoff, health, inbox, seller


def build_router() -> Router:
    router = Router()
    for module in (health, buyer, capture, handoff, seller, catalog, inbox, assistant, cleanup):
        router.include(module.router)
    return router
