"""The e2e tests use the fixtures of the pipeline tests: moto, the fake AI client and the recording trigger."""

from __future__ import annotations

from tests.pipeline.conftest import _fresh_clients, _moto, fake_ai, trigger  # noqa: F401
