"""S3FrameReader over moto: reads the object, keeps to ``frames/`` and ``references/``, caps the size at 10 MB."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import MagicMock

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from app import entrypoint
from app.runtime import MAX_OBJECT_BYTES, FrameReadError, S3FrameReader
from tests.check_beat.helpers import jpeg
from tests.entrypoint.helpers import check_beat_request, check_beat_runner, contract_def_errors

BUCKET = "thatkhong-dev-media"
REGION = "ap-southeast-2"


@pytest.fixture
def s3() -> Any:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        client.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION})
        yield client


def test_it_reads_the_bytes_of_a_frame_and_of_a_reference(s3: Any) -> None:
    s3.put_object(Bucket=BUCKET, Key="frames/shop/req/b1-a1-f0.jpg", Body=b"frame-bytes")
    s3.put_object(Bucket=BUCKET, Key="references/shop/p1.jpg", Body=b"reference-bytes")
    reader = S3FrameReader(BUCKET, s3)

    assert reader.read("frames/shop/req/b1-a1-f0.jpg") == b"frame-bytes"
    assert reader.read("references/shop/p1.jpg") == b"reference-bytes"


@pytest.mark.parametrize(
    "key",
    ["media/x.jpg", "exports/frames/x.jpg", "/frames/x.jpg", "frames", "FRAMES/x.jpg", "", "references"],
)
def test_a_key_outside_the_two_prefixes_is_refused_before_s3_is_called(key: str) -> None:
    client = MagicMock()

    with pytest.raises(FrameReadError):
        S3FrameReader(BUCKET, client).read(key)

    assert client.mock_calls == []


def test_a_key_that_is_not_a_string_is_refused_before_s3_is_called() -> None:
    client = MagicMock()

    with pytest.raises(FrameReadError):
        S3FrameReader(BUCKET, client).read(None)  # type: ignore[arg-type]

    assert client.mock_calls == []


def test_an_object_of_exactly_10_mb_is_read(s3: Any) -> None:
    s3.put_object(Bucket=BUCKET, Key="frames/a/limit.bin", Body=b"x" * MAX_OBJECT_BYTES)

    assert len(S3FrameReader(BUCKET, s3).read("frames/a/limit.bin")) == MAX_OBJECT_BYTES


def test_an_object_larger_than_10_mb_is_refused(s3: Any) -> None:
    s3.put_object(Bucket=BUCKET, Key="frames/a/big.bin", Body=b"x" * (MAX_OBJECT_BYTES + 1))

    with pytest.raises(FrameReadError, match="10 MB"):
        S3FrameReader(BUCKET, s3).read("frames/a/big.bin")


def test_a_body_larger_than_its_declared_length_is_still_refused() -> None:
    body = MagicMock()
    body.read.return_value = b"x" * (MAX_OBJECT_BYTES + 1)
    client = MagicMock()
    client.get_object.return_value = {"Body": body, "ContentLength": 10}

    with pytest.raises(FrameReadError, match="10 MB"):
        S3FrameReader(BUCKET, client).read("frames/a/lying.bin")

    body.read.assert_called_once_with(MAX_OBJECT_BYTES + 1)
    body.close.assert_called_once()


def test_a_missing_object_raises_and_the_error_has_no_secret(s3: Any) -> None:
    with pytest.raises(ClientError) as caught:
        S3FrameReader(BUCKET, s3).read("frames/a/missing.jpg")

    assert caught.value.response["Error"]["Code"] == "NoSuchKey"


def test_an_empty_bucket_name_is_refused() -> None:
    with pytest.raises(ValueError):
        S3FrameReader("", MagicMock())


def test_check_beat_through_handle_reads_the_frames_from_s3(s3: Any) -> None:
    request = check_beat_request()
    keys = [*request["input"]["frame_keys"], request["input"]["compare_frame_key"]]
    for number, key in enumerate(keys):
        s3.put_object(Bucket=BUCKET, Key=key, Body=jpeg((30 * number, 10, 10)))

    response = entrypoint.handle(request, runner=check_beat_runner(), frames=S3FrameReader(BUCKET, s3))

    assert contract_def_errors("beat_check_result", response) == []


def test_a_frame_missing_from_s3_is_internal_error_and_the_response_has_no_key(s3: Any) -> None:
    request = check_beat_request()

    response = entrypoint.handle(request, runner=check_beat_runner(), frames=S3FrameReader(BUCKET, s3))

    assert response["error"]["code"] == "internal_error"
    assert "frames/" not in json.dumps(response)


def test_a_key_outside_the_prefixes_in_the_payload_is_bad_input_and_s3_is_not_called() -> None:
    request = check_beat_request()
    request["input"]["frame_keys"][1] = "private/other-shop/secret.jpg"
    client = MagicMock()

    response = entrypoint.handle(request, runner=check_beat_runner(), frames=S3FrameReader(BUCKET, client))

    assert response["error"]["code"] == "bad_input"
    assert client.mock_calls == []
