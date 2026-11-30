"""The media bucket (docs/contracts/data.md section 3): presigned URLs and the check of an uploaded object.

Only seller reference images are handled here (C2b); the buyer's frames are C2c. A presigned URL is a credential, so
nothing in this module logs one, and no error message holds one.

- `reference_key(shop_id, image_id)` is `references/{shop_id}/{image_id}.jpg`. The shop id always comes from the
  seller's cookie, so an `image_id` that belongs to another shop points at a key that does not exist here.
- The upload URL is a `PUT` that must carry `Content-Type: image/jpeg`: the type is part of the signature.
- One boto3 client is built per Lambda container; signing needs no network call.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING, Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config import get_settings

if TYPE_CHECKING:
    from mypy_boto3_s3.client import S3Client

JPEG = "image/jpeg"
UPLOAD_URL_TTL_S = 15 * 60  # time the seller has to PUT the file
READ_URL_TTL_S = 15 * 60  # api.md: every image URL is a presigned GET of 15 minutes

_CLIENT_CONFIG = Config(
    signature_version="s3v4",
    s3={"addressing_style": "virtual"},
    connect_timeout=2,
    read_timeout=5,
    retries={"max_attempts": 3, "mode": "standard"},
)
_NOT_FOUND_CODES = frozenset({"404", "NoSuchKey", "NotFound"})


@cache
def _client(region: str) -> S3Client:
    return boto3.client("s3", region_name=region, config=_CLIENT_CONFIG)


def reset_cache() -> None:
    """Forget the cached client. Tests call this so each one builds its client inside its own moto context."""
    _client.cache_clear()


def reference_key(shop_id: str, image_id: str) -> str:
    return f"references/{shop_id}/{image_id}.jpg"


def presign_put_jpeg(key: str) -> str:
    """A `PUT` URL for `key`, good for `UPLOAD_URL_TTL_S`, that only accepts `Content-Type: image/jpeg`."""
    settings = get_settings()
    url: str = _client(settings.aws_region).generate_presigned_url(
        "put_object",
        Params={"Bucket": settings.media_bucket, "Key": key, "ContentType": JPEG},
        ExpiresIn=UPLOAD_URL_TTL_S,
    )
    return url


def presign_get(key: str) -> str:
    """A `GET` URL for `key`, good for `READ_URL_TTL_S`."""
    settings = get_settings()
    url: str = _client(settings.aws_region).generate_presigned_url(
        "get_object",
        Params={"Bucket": settings.media_bucket, "Key": key},
        ExpiresIn=READ_URL_TTL_S,
    )
    return url


@dataclass(frozen=True, slots=True)
class ObjectInfo:
    content_type: str
    size: int


def head(key: str) -> ObjectInfo | None:
    """`HeadObject` for `key`: its type and size, or None when there is no such object. Any other failure raises."""
    settings = get_settings()
    try:
        answer: Any = _client(settings.aws_region).head_object(Bucket=settings.media_bucket, Key=key)
    except ClientError as error:
        if str(error.response.get("Error", {}).get("Code", "")) in _NOT_FOUND_CODES:
            return None
        raise
    return ObjectInfo(content_type=str(answer.get("ContentType", "")), size=int(answer.get("ContentLength", 0)))
