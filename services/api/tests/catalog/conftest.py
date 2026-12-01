"""Fixtures of the catalog tests (C2e): the AWS fakes, and two shops."""

from __future__ import annotations

import pytest

from tests.seller_helpers import OTHER_PASSWORD, OTHER_PHONE, Seller, make_seller


@pytest.fixture(autouse=True)
def _aws(tables: None, session_key: bytes, media_bucket: str) -> None:
    """DynamoDB tables, the signing key and the media bucket, all under moto."""


@pytest.fixture
def seller() -> Seller:
    return make_seller()


@pytest.fixture
def other_seller() -> Seller:
    return make_seller(phone=OTHER_PHONE, password=OTHER_PASSWORD, shop_name="Shop B")
