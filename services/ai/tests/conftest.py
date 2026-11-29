"""Test-wide guard: no test may open a network connection (docs/contracts/llm.md section 9)."""

from __future__ import annotations

import socket
from typing import Any, NoReturn

import pytest


class NetworkBlockedError(RuntimeError):
    """Raised when a test (or code under test) tries to use the network.

    A RuntimeError and not an OSError, so that no ``except OSError`` or ``except ConnectionError`` in the code
    under test mistakes the block for an ordinary connection failure and carries on.

    Libraries can still wrap it. The Anthropic SDK turns any exception raised while it sends a request into
    ``APIConnectionError``; the LLM layer reports that as ``LLMUnavailableError`` and the runner retries it. The
    block error is then found in ``__cause__`` (see tests/llm/test_socket_guard.py).
    """


def _blocked(*args: Any, **kwargs: Any) -> NoReturn:
    raise NetworkBlockedError("network access is disabled in tests (see tests/conftest.py)")


@pytest.fixture(autouse=True)
def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket.socket, "connect", _blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", _blocked)
    monkeypatch.setattr(socket.socket, "sendto", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)
    monkeypatch.setattr(socket, "getaddrinfo", _blocked)
