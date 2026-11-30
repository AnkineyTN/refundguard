"""app.signing_key: the session key comes from SSM, stays in memory, and the app fails closed without it.

The parameter holds the base64 text of 32 random bytes (docs/contracts/infra.md section 6); the key the app signs
and hashes with is those 32 decoded bytes.
"""

from __future__ import annotations

import base64
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError, EndpointConnectionError

from app import signing_key
from app.config import ConfigError, get_settings
from tests.conftest import TEST_SESSION_KEY, TEST_SESSION_KEY_BYTES


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def put_parameter(value: str, name: str | None = None) -> None:
    settings = get_settings()
    ssm = boto3.client("ssm", region_name=settings.aws_region)
    ssm.put_parameter(Name=name or settings.session_key_param, Value=value, Type="SecureString", Overwrite=True)


KEY32 = bytes(range(32))
# 32 bytes whose base64 text uses "+" and "/", so the same bytes can be written in the URL-safe alphabet too.
PLUS_SLASH32 = bytes([0xFB, 0xFF, 0xBF]) * 10 + bytes([0xFB, 0xFF])


# --------------------------------------------------------------------------------------------- the key


def test_the_key_is_read_from_ssm(session_key: bytes) -> None:
    assert signing_key.get_signing_key() == session_key == TEST_SESSION_KEY_BYTES


def test_the_key_is_the_32_decoded_bytes_not_the_text(session_key: bytes) -> None:
    key = signing_key.get_signing_key()
    assert len(key) == 32
    assert key == base64.b64decode(TEST_SESSION_KEY)
    assert key != TEST_SESSION_KEY.encode("ascii")  # the 44 characters of the parameter are not the HMAC key
    assert signing_key.KEY_BYTES == 32


@pytest.mark.usefixtures("aws")
def test_the_parameter_name_comes_from_session_key_param(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SESSION_KEY_PARAM", "/thatkhong/prod/session-signing-key")
    put_parameter(b64(KEY32), "/thatkhong/prod/session-signing-key")
    assert signing_key.get_signing_key() == KEY32


@pytest.mark.usefixtures("aws")
def test_the_default_parameter_name_follows_the_stage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STAGE", "dev")
    put_parameter(b64(KEY32[::-1]), "/thatkhong/dev/session-signing-key")
    assert signing_key.get_signing_key() == KEY32[::-1]


def test_the_parameter_is_requested_decrypted(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    class FakeSsm:
        def get_parameter(self, **kwargs: Any) -> dict[str, Any]:
            seen.update(kwargs)
            return {"Parameter": {"Value": TEST_SESSION_KEY}}

    monkeypatch.setattr(boto3, "client", lambda service, **kwargs: FakeSsm() if service == "ssm" else None)
    assert signing_key.get_signing_key() == TEST_SESSION_KEY_BYTES
    assert seen == {"Name": "/thatkhong/local/session-signing-key", "WithDecryption": True}


@pytest.mark.usefixtures("aws")
def test_surrounding_whitespace_is_not_part_of_the_key() -> None:
    put_parameter(f"  {TEST_SESSION_KEY}\n")
    assert signing_key.get_signing_key() == TEST_SESSION_KEY_BYTES


@pytest.mark.usefixtures("aws")
def test_any_32_bytes_are_a_key() -> None:
    """The check is about the format, not about how random the bytes look (that is C1a's job when it makes the key)."""
    for raw in (bytes(32), bytes([255]) * 32, PLUS_SLASH32):
        signing_key.reset_cache()
        put_parameter(b64(raw))
        assert signing_key.get_signing_key() == raw


# ------------------------------------------------------------------------------------------ kept in memory


def test_the_key_is_kept_between_calls(session_key: bytes) -> None:
    """One SSM read per Lambda container: once read, the parameter is not asked for again."""
    assert signing_key.get_signing_key() == session_key
    ssm = boto3.client("ssm", region_name=get_settings().aws_region)
    ssm.delete_parameter(Name=get_settings().session_key_param)
    assert signing_key.get_signing_key() == session_key  # still the cached value; SSM has nothing now
    signing_key.reset_cache()
    with pytest.raises(ConfigError):
        signing_key.get_signing_key()


def test_ssm_is_asked_only_once(session_key: bytes, monkeypatch: pytest.MonkeyPatch) -> None:
    built: list[str] = []
    real: Any = boto3.client

    def counting(service: str, *args: Any, **kwargs: Any) -> Any:
        built.append(service)
        return real(service, *args, **kwargs)

    monkeypatch.setattr(boto3, "client", counting)
    for _ in range(5):
        assert signing_key.get_signing_key() == session_key
    assert built == ["ssm"]


# ------------------------------------------------------------------------------------------- fail closed


@pytest.mark.usefixtures("aws")
def test_a_missing_parameter_fails_closed() -> None:
    with pytest.raises(signing_key.SigningKeyError, match="ParameterNotFound"):
        signing_key.get_signing_key()


@pytest.mark.usefixtures("aws")
def test_a_signing_key_error_is_a_config_error() -> None:
    """So the handler logs its text (no secret in it) and answers 500 internal_error."""
    assert issubclass(signing_key.SigningKeyError, ConfigError)


@pytest.mark.usefixtures("aws")
def test_a_failed_read_is_not_cached() -> None:
    with pytest.raises(signing_key.SigningKeyError):
        signing_key.get_signing_key()
    put_parameter(TEST_SESSION_KEY)
    assert signing_key.get_signing_key() == TEST_SESSION_KEY_BYTES


@pytest.mark.parametrize("code", ["AccessDeniedException", "ThrottlingException", "InternalServerError"])
def test_an_aws_error_fails_closed_and_names_only_the_code(code: str, monkeypatch: pytest.MonkeyPatch) -> None:
    class Failing:
        def get_parameter(self, **_kwargs: Any) -> Any:
            raise ClientError({"Error": {"Code": code, "Message": "secret details of the account"}}, "GetParameter")

    monkeypatch.setattr(boto3, "client", lambda *_a, **_k: Failing())
    with pytest.raises(signing_key.SigningKeyError) as caught:
        signing_key.get_signing_key()
    assert code in str(caught.value)
    assert "secret details" not in str(caught.value)


def test_a_network_failure_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    class Unreachable:
        def get_parameter(self, **_kwargs: Any) -> Any:
            raise EndpointConnectionError(endpoint_url="https://ssm.ap-southeast-1.amazonaws.com")

    monkeypatch.setattr(boto3, "client", lambda *_a, **_k: Unreachable())
    with pytest.raises(signing_key.SigningKeyError, match="EndpointConnectionError"):
        signing_key.get_signing_key()


def test_a_response_without_a_value_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    class Odd:
        def get_parameter(self, **_kwargs: Any) -> dict[str, Any]:
            return {"Parameter": {}}

    monkeypatch.setattr(boto3, "client", lambda *_a, **_k: Odd())
    with pytest.raises(signing_key.SigningKeyError):
        signing_key.get_signing_key()


# What must NOT be accepted as the key: anything that is not the base64 text (standard alphabet, with padding) of
# exactly 32 bytes. A passphrase of 16 or more characters used to be taken as it was.
BAD_VALUES = [
    pytest.param("   ", id="blank"),
    pytest.param("  \n  ", id="only-newlines"),
    pytest.param("abcdefg123", id="not-base64"),
    pytest.param("q" * 15, id="15-letters"),
    pytest.param("this is not base64!", id="plain-text"),
    pytest.param("test-only-session-signing-key-9f3a7c1e5b2d4a60", id="a-passphrase-of-46-characters"),
    pytest.param("ключ" * 11, id="not-ascii"),
    pytest.param(b64(bytes(16)), id="decodes-to-16-bytes"),
    pytest.param(b64(bytes(31)), id="decodes-to-31-bytes"),
    pytest.param(b64(bytes(33)), id="decodes-to-33-bytes"),
    pytest.param(b64(bytes(64)), id="decodes-to-64-bytes"),
    pytest.param(b64(KEY32).rstrip("="), id="32-bytes-without-padding"),
    pytest.param(b64(PLUS_SLASH32).replace("+", "-").replace("/", "_"), id="32-bytes-in-the-urlsafe-alphabet"),
    pytest.param(b64(KEY32)[:20] + " " + b64(KEY32)[20:], id="space-inside"),
    pytest.param(b64(KEY32) + "!", id="junk-after-the-padding"),
]


@pytest.mark.usefixtures("aws")
@pytest.mark.parametrize("value", BAD_VALUES)
def test_a_value_that_is_not_the_base64_of_32_bytes_is_refused(value: str) -> None:
    put_parameter(value)
    with pytest.raises(signing_key.SigningKeyError) as caught:
        signing_key.get_signing_key()
    text = str(caught.value) + repr(caught.value) + repr(caught.value.args)
    if value.strip():
        assert value.strip() not in text  # the value never appears in the error
    assert caught.value.__cause__ is None  # nor in a chained exception that a traceback would print


@pytest.mark.usefixtures("aws")
def test_every_bad_value_gets_the_same_message_so_the_log_does_not_describe_the_key() -> None:
    messages = set()
    for value in ("abcdefg123", b64(bytes(16)), b64(bytes(33)), "   "):
        signing_key.reset_cache()
        put_parameter(value)
        with pytest.raises(signing_key.SigningKeyError) as caught:
            signing_key.get_signing_key()
        messages.add(str(caught.value))
    assert len(messages) == 1
    assert "32" in messages.pop()  # it says what is expected, not what was found


@pytest.mark.usefixtures("aws")
def test_a_refused_value_is_not_cached() -> None:
    put_parameter("abcdefg123")
    with pytest.raises(signing_key.SigningKeyError):
        signing_key.get_signing_key()
    put_parameter(TEST_SESSION_KEY)
    assert signing_key.get_signing_key() == TEST_SESSION_KEY_BYTES
