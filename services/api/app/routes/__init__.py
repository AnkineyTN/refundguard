"""Route modules. Each one has a `router`; `build_router` joins them in the order they are listed."""

from __future__ import annotations

from app.router import Router
from app.routes import buyer, catalog, health, inbox, seller


def build_router() -> Router:
    router = Router()
    for module in (health, buyer, seller, catalog, inbox):
        router.include(module.router)
    return router
