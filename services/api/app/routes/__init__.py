"""Route modules. Each one has a `router`; `build_router` joins them in the order they are listed."""

from __future__ import annotations

from app.router import Router
from app.routes import buyer, health


def build_router() -> Router:
    router = Router()
    for module in (health, buyer):
        router.include(module.router)
    return router
