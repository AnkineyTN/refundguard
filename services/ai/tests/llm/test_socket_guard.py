"""tests/conftest.py must block every kind of network use, for every test."""

from __future__ import annotations

import socket

import anthropic
import pytest

BLOCKED = "network access is disabled"


def test_create_connection_is_blocked() -> None:
    with pytest.raises(RuntimeError, match=BLOCKED):
        socket.create_connection(("127.0.0.1", 9), timeout=0.1)


@pytest.mark.parametrize("address", [("127.0.0.1", 9), ("93.184.216.34", 80), ("::1", 9, 0, 0)])
def test_a_raw_socket_cannot_connect(address: tuple[object, ...]) -> None:
    family = socket.AF_INET6 if address[0] == "::1" else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        with pytest.raises(RuntimeError, match=BLOCKED):
            sock.connect(address)
        with pytest.raises(RuntimeError, match=BLOCKED):
            sock.connect_ex(address)


def test_udp_sends_are_blocked() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock, pytest.raises(RuntimeError, match=BLOCKED):
        sock.sendto(b"x", ("127.0.0.1", 9))


def test_dns_lookups_are_blocked() -> None:
    with pytest.raises(RuntimeError, match=BLOCKED):
        socket.getaddrinfo("api.anthropic.com", 443)


def test_a_real_sdk_client_cannot_reach_the_network_either() -> None:
    with pytest.raises(RuntimeError, match=BLOCKED):  # refuse to go on when the guard is missing
        socket.create_connection(("127.0.0.1", 9), timeout=0.1)
    client = anthropic.Anthropic(api_key="dummy-key-test", max_retries=0)
    with pytest.raises(anthropic.APIConnectionError) as info:
        client.messages.create(model="claude-haiku-5-5", max_tokens=8, messages=[{"role": "user", "content": "hi"}])
    cause: BaseException | None = info.value
    while cause is not None and BLOCKED not in str(cause):
        cause = cause.__cause__ or cause.__context__
    assert cause is not None, "the connection attempt must have been stopped by the socket guard"
