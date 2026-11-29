"""Offline test policy (docs/09-agent-workflow.md): fake AWS credentials and no network.

Importing this module has a side effect on purpose: it overwrites the AWS environment of the
whole test process with fake values, so a developer's real keys or profile can never reach a test.
`tests/conftest.py` imports it before anything that builds a boto3 client.
"""

from __future__ import annotations

import os
import socket
from pathlib import Path
from typing import Any, NoReturn

import pytest

_HERE = Path(__file__).resolve().parent

FAKE_AWS_ENV = {
    "AWS_ACCESS_KEY_ID": "testing",
    "AWS_SECRET_ACCESS_KEY": "testing",
    "AWS_SESSION_TOKEN": "testing",
    "AWS_SECURITY_TOKEN": "testing",
    "AWS_DEFAULT_REGION": "ap-southeast-1",
    "AWS_REGION": "ap-southeast-1",
    # Point the shared files at paths that do not exist, so no real profile is read.
    "AWS_SHARED_CREDENTIALS_FILE": str(_HERE / "no-such-aws-credentials"),
    "AWS_CONFIG_FILE": str(_HERE / "no-such-aws-config"),
    # No instance-metadata lookups.
    "AWS_EC2_METADATA_DISABLED": "true",
}

# Variables that would send boto3 to another credential source or to a custom endpoint.
REDIRECTING_ENV = (
    "AWS_PROFILE",
    "AWS_ENDPOINT_URL",
    "AWS_ENDPOINT_URL_DYNAMODB",
    "AWS_ENDPOINT_URL_S3",
    "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI",
    "AWS_CONTAINER_CREDENTIALS_FULL_URI",
    "AWS_WEB_IDENTITY_TOKEN_FILE",
    "AWS_ROLE_ARN",
)


def apply_fake_aws_env() -> None:
    for name in REDIRECTING_ENV:
        os.environ.pop(name, None)
    os.environ.update(FAKE_AWS_ENV)


class NetworkBlockedError(RuntimeError):
    """Raised when a test tries to open a network connection or resolve a host name."""


def _blocked(*_args: Any, **_kwargs: Any) -> NoReturn:
    raise NetworkBlockedError("network access is blocked in tests (docs/09: tests run offline)")


def block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every outgoing connection fail. moto answers in-process and never needs a socket."""
    monkeypatch.setattr(socket.socket, "connect", _blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)
    monkeypatch.setattr(socket, "getaddrinfo", _blocked)


apply_fake_aws_env()
