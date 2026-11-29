"""S3FrameReader: the real ``FrameReader`` of ``check_beat`` and ``assess`` (docs/contracts/infra.md section 3).

``AiFunction`` may read only ``frames/*`` and ``references/*`` of the media bucket. The reader enforces the same
rule before it calls S3, and refuses an object larger than 10 MB, so one bad key or file cannot make the function
read arbitrary data or run out of memory. Messages never contain the key.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

ALLOWED_PREFIXES = ("frames/", "references/")
MAX_OBJECT_BYTES = 10 * 1024 * 1024


class FrameReadError(Exception):
    """A frame cannot be read. The modes turn it into ``internal_error``; the message holds no key."""


class S3FrameReader:
    def __init__(self, bucket: str, client: S3Client) -> None:
        if not bucket:
            raise ValueError("the media bucket name is empty")
        self._bucket = bucket
        self._client = client

    def read(self, s3_key: str) -> bytes:
        if not isinstance(s3_key, str) or not s3_key.startswith(ALLOWED_PREFIXES):
            raise FrameReadError("the key is outside frames/ and references/")
        response = self._client.get_object(Bucket=self._bucket, Key=s3_key)
        body = response["Body"]
        try:
            if response.get("ContentLength", 0) > MAX_OBJECT_BYTES:
                raise FrameReadError("the object is larger than 10 MB")
            data = body.read(MAX_OBJECT_BYTES + 1)
        finally:
            body.close()
        if len(data) > MAX_OBJECT_BYTES:
            raise FrameReadError("the object is larger than 10 MB")
        return data
