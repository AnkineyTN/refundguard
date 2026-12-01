"""A pretend SMTP server and the settings that switch the decision email on (E2).

Nothing here opens a socket: `Outbox.factory` stands in for `smtplib.SMTP` (`mailer.smtp_factory`) and `Outbox.mono`
stands in for `time.monotonic` (`mailer.monotonic`), so a test can say how long each SMTP step takes and what it
answers. The `outbox` and `mail_on` fixtures of `tests/conftest.py` install them.
"""

from __future__ import annotations

import email
import smtplib
from dataclasses import dataclass, field
from email import policy
from email.message import EmailMessage
from typing import Any, cast

import boto3

from app import mailer
from app.config import Settings

STEPS = ("connect", "ehlo", "starttls", "login", "mail", "rcpt", "data")
SENDER = "thatkhong.sender@example.net"
APP_PASSWORD = "abcd efgh ijkl mnop"
# What a real server may write back: it can quote the address. No test lets this reach a log line or a record.
SERVER_TEXT = b"5.7.8 Username and Password not accepted for lan.pham@example.com"


class FakeMono:
    """The clock of one attempt (`time.monotonic`): it moves only when a test or a pretend SMTP step moves it."""

    def __init__(self) -> None:
        self.t = 1000.0

    def now(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


@dataclass
class Attempt:
    """What one connection does. `fail_at` is the step that fails with `error`; `seconds` is how long each step
    takes on the fake clock; `rcpt_code` is the SMTP answer to RCPT (a refusal is an answer, not an exception)."""

    fail_at: str | None = None
    error: Exception | None = None
    seconds: dict[str, float] = field(default_factory=dict)
    rcpt_code: int = 250


def disconnected() -> Exception:
    return smtplib.SMTPServerDisconnected("Connection unexpectedly closed: lan.pham@example.com")


def auth_error() -> Exception:
    return smtplib.SMTPAuthenticationError(535, SERVER_TEXT)


@dataclass
class Sent:
    sender: str
    recipient: str
    raw: bytes

    def parsed(self) -> EmailMessage:
        message = email.message_from_bytes(self.raw, policy=policy.default)
        assert isinstance(message, EmailMessage)
        return message

    def text(self) -> str:
        body = self.parsed().get_body(preferencelist=("plain",))
        assert body is not None
        return cast("str", body.get_content())


class Connection:
    def __init__(self, box: Outbox, plan: Attempt) -> None:
        self._box = box
        self._plan = plan
        self.sock: Any = None
        self.timeouts: list[float] = []  # every value the app set, oldest first
        self._sender = ""
        self._recipient = ""
        self.closed = False

    @property
    def timeout(self) -> float:
        return self.timeouts[-1]

    @timeout.setter
    def timeout(self, value: float) -> None:
        self.timeouts.append(value)

    def step(self, name: str) -> None:
        self._box.mono.advance(self._plan.seconds.get(name, 0.0))
        self._box.steps.append(name)
        if self._plan.fail_at == name:
            assert self._plan.error is not None
            raise self._plan.error

    def ehlo(self) -> tuple[int, bytes]:
        self.step("ehlo")
        return 250, b"ok"

    def starttls(self, *, context: Any) -> tuple[int, bytes]:
        self.step("starttls")
        return 220, b"ready"

    def login(self, user: str, password: str) -> tuple[int, bytes]:
        assert (user, password) == (SENDER, APP_PASSWORD)
        self.step("login")
        return 235, b"ok"

    def mail(self, sender: str) -> tuple[int, bytes]:
        self.step("mail")
        self._sender = sender
        return 250, b"ok"

    def rcpt(self, recip: str) -> tuple[int, bytes]:
        self.step("rcpt")
        self._recipient = recip
        return self._plan.rcpt_code, SERVER_TEXT

    def data(self, msg: bytes) -> tuple[int, bytes]:
        self._box.messages.append(Sent(self._sender, self._recipient, msg))  # it may have gone out before the error
        self.step("data")
        return 250, b"queued"

    def quit(self) -> tuple[int, bytes]:
        return 221, b"bye"

    def close(self) -> None:
        self.closed = True


class Outbox:
    """Every connection the app opens, and every message a server accepted (or may have accepted)."""

    def __init__(self) -> None:
        self.mono = FakeMono()
        self.plans: list[Attempt] = []  # one per connection, in order; missing means a clean success
        self.connections: list[Connection] = []
        self.opened: list[tuple[str, int]] = []
        self.steps: list[str] = []
        self.messages: list[Sent] = []

    def script(self, *plans: Attempt) -> None:
        self.plans.extend(plans)

    def factory(self, host: str, port: int, timeout: float = 0.0, local_hostname: str | None = None) -> Connection:
        index = len(self.connections)
        plan = self.plans[index] if index < len(self.plans) else Attempt()
        connection = Connection(self, plan)
        connection.timeout = timeout
        self.connections.append(connection)
        self.opened.append((host, port))
        connection.step("connect")
        return connection


@dataclass
class MailSetup:
    """The settings the mailer sees. `set` changes them; the default is a deployed stage with sending on."""

    patch: Any
    outbox: Outbox

    def set(self, **env: str) -> Settings:
        values = {"STAGE": "dev", "TABLE_PREFIX": "tk-test-", **env}
        settings = Settings.from_env(values)
        self.patch(mailer, "get_settings", lambda: settings)
        mailer.reset_cache()
        return settings

    def ssm(self, settings: Settings, *, sender: str | None = SENDER, password: str | None = APP_PASSWORD) -> None:
        client = boto3.client("ssm", region_name=settings.aws_region)
        if sender is not None:
            client.put_parameter(Name=settings.smtp_sender_param, Value=sender, Type="String", Overwrite=True)
        if password is not None:
            client.put_parameter(Name=settings.smtp_password_param, Value=password, Type="SecureString", Overwrite=True)
