"""The test setup itself: no test may reach the network or a real AWS account."""

from __future__ import annotations

import os
import socket

import boto3
import pytest

from tests.offline import FAKE_AWS_ENV, NetworkBlockedError


def test_sockets_are_blocked() -> None:
    with pytest.raises(NetworkBlockedError):
        socket.create_connection(("127.0.0.1", 9))
    with pytest.raises(NetworkBlockedError):
        socket.socket(socket.AF_INET, socket.SOCK_STREAM).connect(("127.0.0.1", 9))
    with pytest.raises(NetworkBlockedError):
        socket.socket(socket.AF_INET, socket.SOCK_STREAM).connect_ex(("127.0.0.1", 9))


def test_host_names_are_not_resolved() -> None:
    with pytest.raises(NetworkBlockedError):
        socket.getaddrinfo("dynamodb.ap-southeast-1.amazonaws.com", 443)


def test_aws_credentials_are_fake() -> None:
    for name, value in FAKE_AWS_ENV.items():
        assert os.environ[name] == value
    assert os.environ["AWS_ACCESS_KEY_ID"] == "testing"
    for name in ("AWS_PROFILE", "AWS_ENDPOINT_URL", "AWS_ENDPOINT_URL_DYNAMODB"):
        assert name not in os.environ


def test_boto3_resolves_only_the_fake_credentials() -> None:
    credentials = boto3.Session().get_credentials()
    assert credentials is not None
    assert credentials.access_key == "testing"
    assert credentials.secret_key == "testing"
