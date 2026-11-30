"""Fixtures of the C4 rate-limit tests: the same moto set-up as the C2c tests (tables, bucket, key, clock, fake AI)."""

from __future__ import annotations

from tests.capture.conftest import _fresh_clients, _moto, fake_ai, settings_env, shop, trigger

__all__ = ["_fresh_clients", "_moto", "fake_ai", "settings_env", "shop", "trigger"]
