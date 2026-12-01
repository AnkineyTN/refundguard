"""Fixtures of the C4 rate-limit tests: the same moto set-up as the C2c tests (tables, bucket, key, clock, fake AI)."""

from __future__ import annotations

import pytest

from tests.capture.conftest import _fresh_clients, _moto, fake_ai, settings_env, trigger
from tests.capture.helpers import Shop, make_shop

__all__ = ["_fresh_clients", "_moto", "fake_ai", "settings_env", "shop", "trigger"]


@pytest.fixture
def shop() -> Shop:
    """A shop whose order has four lines of four different products (an order never repeats a product)."""
    return make_shop(("Coc gom men lam", "Dia gom", "Binh hoa", "To su"))
