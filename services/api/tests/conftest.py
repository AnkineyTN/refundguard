"""Shared fixtures. Every test runs offline (docs/09-agent-workflow.md): DynamoDB, S3 and SSM answer from moto.

- Fake AWS credentials: importing `tests.offline` below overwrites the AWS_* variables of the whole test process,
  so a developer's real keys or profile can never reach boto3.
- Sockets blocked: the autouse `_block_network` fixture makes every connect and DNS lookup raise, so a call that
  escaped moto would fail loudly instead of reaching AWS.
"""

from __future__ import annotations

import base64
import hashlib
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any, cast

import boto3
import pytest
from moto import mock_aws

from app import clock, db, mailer, media, signing_key
from app.config import ENV_VARS, get_settings
from app.tables import create_tables
from tests import offline
from tests.fake_clock import FakeClock
from tests.mail_helpers import MailSetup, Outbox

if TYPE_CHECKING:
    from mypy_boto3_s3.literals import BucketLocationConstraintType

# The session signing key, as infra.md section 6 describes it: 32 random bytes, kept in SSM as base64 text. These are
# fixed (a hash of a label) so tests repeat, and they are only ever used against moto.
TEST_SESSION_KEY_BYTES = hashlib.sha256(b"thatkhong tests: session signing key").digest()
TEST_SESSION_KEY = base64.b64encode(TEST_SESSION_KEY_BYTES).decode("ascii")  # the value in the SSM parameter

# scrypt with the parameters of api.md takes ~100-200 ms, and the account tests run it thousands of times. It is a
# pure function, so each result is computed once per test process and reused: the answers are the real ones, only
# the repeats are free. Tests that count scrypt calls wrap this function and see every call.
_REAL_SCRYPT = hashlib.scrypt
_SCRYPT_RESULTS: dict[tuple[Any, ...], bytes] = {}


def _memoized_scrypt(
    password: bytes, *, salt: bytes, n: int, r: int, p: int, maxmem: int = 0, dklen: int = 64
) -> bytes:
    key = (password, salt, n, r, p, maxmem, dklen)
    if key not in _SCRYPT_RESULTS:
        _SCRYPT_RESULTS[key] = _REAL_SCRYPT(password, salt=salt, n=n, r=r, p=p, maxmem=maxmem, dklen=dklen)
    return _SCRYPT_RESULTS[key]


@pytest.fixture(autouse=True)
def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    offline.block_network(monkeypatch)


@pytest.fixture(autouse=True)
def _memoize_scrypt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hashlib, "scrypt", _memoized_scrypt)


@pytest.fixture(autouse=True)
def _clean_app_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Start every test from the local defaults, with a test table prefix and no origin secret."""
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TABLE_PREFIX", "tk-test-")
    monkeypatch.setenv("AI_RUNTIME", "fake")
    db.reset_cache()
    signing_key.reset_cache()
    media.reset_cache()
    yield
    db.reset_cache()
    signing_key.reset_cache()
    media.reset_cache()


@pytest.fixture
def aws() -> Iterator[None]:
    """In-process AWS (moto). Nothing leaves the process."""
    with mock_aws():
        yield


@pytest.fixture
def tables(aws: None) -> list[str]:
    """The 9 DynamoDB tables of docs/contracts/data.md, created in moto under the test prefix."""
    return create_tables(db.dynamodb_client(), get_settings().table_prefix)


@pytest.fixture
def media_bucket(aws: None) -> str:
    """The media bucket of docs/contracts/data.md section 3, created in moto under the configured name."""
    settings = get_settings()
    s3 = boto3.client("s3", region_name=settings.aws_region)
    s3.create_bucket(
        Bucket=settings.media_bucket,
        CreateBucketConfiguration={"LocationConstraint": cast("BucketLocationConstraintType", settings.aws_region)},
    )
    return settings.media_bucket


@pytest.fixture
def session_key(aws: None) -> bytes:
    """The session signing key in moto SSM, under the default parameter name (C1a creates it by hand in AWS).

    The parameter holds the base64 text (`TEST_SESSION_KEY`); the fixture returns the key as the app uses it for HMAC:
    the 32 decoded bytes (`TEST_SESSION_KEY_BYTES`).
    """
    settings = get_settings()
    ssm = boto3.client("ssm", region_name=settings.aws_region)
    ssm.put_parameter(Name=settings.session_key_param, Value=TEST_SESSION_KEY, Type="SecureString")
    return TEST_SESSION_KEY_BYTES


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    """Freeze `app.clock.now` at 2026-11-29T08:00:00Z. `fake_clock.advance(seconds)` moves it."""
    fake = FakeClock()
    monkeypatch.setattr(clock, "now", fake.now)
    return fake


@pytest.fixture
def outbox(monkeypatch: pytest.MonkeyPatch) -> Iterator[Outbox]:
    """A pretend SMTP server in place of `smtplib.SMTP`, and a fake monotonic clock for the mailer (E2)."""
    box = Outbox()
    monkeypatch.setattr(mailer, "smtp_factory", box.factory)
    monkeypatch.setattr(mailer, "monotonic", box.mono.now)
    mailer.reset_cache()
    yield box
    mailer.reset_cache()


@pytest.fixture
def mail_on(outbox: Outbox, monkeypatch: pytest.MonkeyPatch, aws: None) -> MailSetup:
    """The decision email switched on: stage `dev` for the mailer only, and the two SMTP parameters in moto SSM."""
    setup = MailSetup(monkeypatch.setattr, outbox)
    setup.ssm(setup.set())
    return setup
