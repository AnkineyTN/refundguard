"""The offline setup also serves S3, which C2b (reference images) and C2c (frames) will use."""

from __future__ import annotations

import boto3
import pytest
from mypy_boto3_s3.client import S3Client

from app.config import get_settings


@pytest.mark.usefixtures("aws")
def test_s3_works_in_moto_with_sockets_blocked() -> None:
    settings = get_settings()
    assert settings.aws_region == "ap-southeast-2"  # the region of every resource (infra.md section 1)
    s3: S3Client = boto3.client("s3", region_name="ap-southeast-2")
    s3.create_bucket(Bucket=settings.media_bucket, CreateBucketConfiguration={"LocationConstraint": "ap-southeast-2"})
    key = "references/k7m4q2xa/01KB2Y3J6Q8W4N5T7V9XAC0DEF.jpg"
    s3.put_object(Bucket=settings.media_bucket, Key=key, Body=b"jpeg bytes", ContentType="image/jpeg")
    head = s3.head_object(Bucket=settings.media_bucket, Key=key)
    assert head["ContentLength"] == len(b"jpeg bytes")
    assert head["ContentType"] == "image/jpeg"
