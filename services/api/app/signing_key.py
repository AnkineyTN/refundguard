"""The session signing key (docs/contracts/infra.md section 6).

One secret signs the session cookies and keys the hashes of phone numbers and IPs. It lives in SSM Parameter Store
as a SecureString under `SESSION_KEY_PARAM`, written as `32 random bytes, base64` (for example the output of
`openssl rand -base64 32`), and is read with `GetParameter(WithDecryption=True)`. The key the app uses is those 32
bytes, decoded.

- The value is trimmed of surrounding whitespace, then decoded as standard base64 (`validate=True`: only the base64
  alphabet and correct padding). Anything that is not exactly 32 bytes after decoding is refused, so a passphrase, a
  URL-safe or unpadded spelling, or a key of another length cannot be taken for the key by accident.
- It is read once per Lambda container and kept in memory; a failed read is not remembered, so the next request
  tries again.
- Fail closed: a missing, unreadable, malformed or wrong-length key raises `SigningKeyError`, which the handler
  answers with `500 internal_error`. There is no default and no fallback, so nothing is ever signed with a made-up
  key.
- The key, and anything derived from the value, is never logged: the error messages name the AWS error code or say
  what was expected, and nothing about what was found.
"""

from __future__ import annotations

import base64
from functools import cache
from typing import TYPE_CHECKING

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.config import ConfigError, get_settings

if TYPE_CHECKING:
    from mypy_boto3_ssm.client import SSMClient

KEY_BYTES = 32  # infra.md section 6: "32 byte ngẫu nhiên, base64"

_CLIENT_CONFIG = Config(connect_timeout=2, read_timeout=5, retries={"max_attempts": 3, "mode": "standard"})


class SigningKeyError(ConfigError):
    """The signing key cannot be used. A ConfigError, so the handler logs this text (it never holds the key)."""


@cache
def _load(parameter: str, region: str) -> bytes:
    client: SSMClient = boto3.client("ssm", region_name=region, config=_CLIENT_CONFIG)
    try:
        response = client.get_parameter(Name=parameter, WithDecryption=True)
    except ClientError as error:
        code = error.response.get("Error", {}).get("Code", "unknown")
        raise SigningKeyError(f"cannot read the session signing key from SSM (AWS error {code})") from None
    except BotoCoreError as error:
        raise SigningKeyError(f"cannot read the session signing key from SSM ({type(error).__name__})") from None
    value = str(response.get("Parameter", {}).get("Value", "")).strip()
    try:
        key = base64.b64decode(value, validate=True)
    except ValueError:  # binascii.Error (not base64) is one, and so is the error for a value with non-ASCII text
        key = b""
    # One message for "not base64" and "wrong length": the log says what is expected, never what was found.
    if len(key) != KEY_BYTES:
        raise SigningKeyError(f"the session signing key in SSM must be the base64 text of exactly {KEY_BYTES} bytes")
    return key


def get_signing_key() -> bytes:
    """The key (32 bytes), from memory after the first read. Raises SigningKeyError when there is none to use."""
    settings = get_settings()
    return _load(settings.session_key_param, settings.aws_region)


def reset_cache() -> None:
    """Forget the key. Tests call this so each one reads the key from its own moto SSM."""
    _load.cache_clear()
