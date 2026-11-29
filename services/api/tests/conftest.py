"""Shared fixtures. Every test runs offline (docs/09-agent-workflow.md): DynamoDB and S3 answer from moto.

- Fake AWS credentials: importing `tests.offline` below overwrites the AWS_* variables of the whole test process,
  so a developer's real keys or profile can never reach boto3.
- Sockets blocked: the autouse `_block_network` fixture makes every connect and DNS lookup raise, so a call that
  escaped moto would fail loudly instead of reaching AWS.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from moto import mock_aws

from app import db
from app.config import ENV_VARS, get_settings
from app.tables import create_tables
from tests import offline


@pytest.fixture(autouse=True)
def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    offline.block_network(monkeypatch)


@pytest.fixture(autouse=True)
def _clean_app_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Start every test from the local defaults, with a test table prefix and no origin secret."""
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TABLE_PREFIX", "tk-test-")
    monkeypatch.setenv("AI_RUNTIME", "fake")
    db.reset_cache()
    yield
    db.reset_cache()


@pytest.fixture
def aws() -> Iterator[None]:
    """In-process AWS (moto). Nothing leaves the process."""
    with mock_aws():
        yield


@pytest.fixture
def tables(aws: None) -> list[str]:
    """The 9 DynamoDB tables of docs/contracts/data.md, created in moto under the test prefix."""
    return create_tables(db.dynamodb_client(), get_settings().table_prefix)
