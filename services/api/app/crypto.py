"""Password hashes and keyed hashes (docs/contracts/api.md section 2, data.md `accounts` and `counters`).

- Passwords: `hashlib.scrypt` with n=2^14, r=8, p=1, dklen=32 and a random 16-byte salt, stored as
  `scrypt$16384$8$1$<salt base64>$<hash base64>`. Only these parameters are accepted when checking: the cost comes
  from this file, never from a stored value.
- The password is normalized to NFKC first (NIST SP 800-63B), so the same Vietnamese password typed as composed or
  decomposed characters on two devices is one password.
- `keyed_hash` is HMAC-SHA256 with the session signing key, cut to 32 hex characters: how a phone number or an IP
  address appears in a `counters` key, so the table never holds either of them.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import secrets
import unicodedata

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SALT_BYTES = 16
_SCHEME = "scrypt"

KEYED_HASH_LENGTH = 32  # hex characters kept from the HMAC


def _scrypt(password: str, salt: bytes) -> bytes:
    secret = unicodedata.normalize("NFKC", password).encode("utf-8")
    return hashlib.scrypt(secret, salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=SCRYPT_DKLEN)


def _encode(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    return f"{_SCHEME}${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_encode(salt)}${_encode(_scrypt(password, salt))}"


# What a login checks against when the phone number has no account, so that it costs one scrypt all the same and
# the answer does not come back faster for a phone nobody registered. All-zero salt and hash: no password hashes
# to that.
DUMMY_PASSWORD_HASH = (
    f"{_SCHEME}${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_encode(bytes(SALT_BYTES))}${_encode(bytes(SCRYPT_DKLEN))}"
)


def _decode(text: str, length: int) -> bytes | None:
    try:
        raw = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        return None
    return raw if len(raw) == length else None


def verify_password(password: str, stored: str) -> bool:
    """True if `password` is the one `stored` was made from. A stored value that is not exactly in our format
    is False (never an exception, and no scrypt is run for it)."""
    parts = stored.split("$")
    if len(parts) != 6 or parts[0] != _SCHEME:
        return False
    if parts[1:4] != [str(SCRYPT_N), str(SCRYPT_R), str(SCRYPT_P)]:
        return False
    salt = _decode(parts[4], SALT_BYTES)
    expected = _decode(parts[5], SCRYPT_DKLEN)
    if salt is None or expected is None:
        return False
    return hmac.compare_digest(_scrypt(password, salt), expected)


def keyed_hash(key: bytes, value: str) -> str:
    """HMAC-SHA256(key, value) as 32 hex characters."""
    if not key:
        raise ValueError("refusing to hash with an empty key")
    return hmac.new(key, value.encode("utf-8"), hashlib.sha256).hexdigest()[:KEYED_HASH_LENGTH]
