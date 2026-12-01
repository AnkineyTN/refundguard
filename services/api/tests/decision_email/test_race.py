"""Two decisions at once: two rounds, two records, one send each, no 500 (E2).

moto does not make a conditional write atomic when threads write at once (real DynamoDB does), so a lock around each
write gives moto what the real service has (the Q01 device). The barrier keeps the race: both threads have read the row
before either of them writes.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest

from app import db
from tests.decision_email.conftest import Outbox, decide, emails_of, stored, two_lines
from tests.events import json_body
from tests.seller_helpers import Seller

pytestmark = pytest.mark.usefixtures("tables", "session_key", "media_bucket")


class RacingDb:
    """`db.table("requests")` and `db.dynamodb_client()` seen by the code under test. The first write of a decision
    of each thread (an `UpdateItem` on `requests`, or a `TransactWriteItems`) waits for the other thread."""

    def __init__(self, table_factory: Any, client: Any, parties: int) -> None:
        self._table_factory = table_factory
        self._client = client
        self._barrier = threading.Barrier(parties)
        self._lock = threading.RLock()
        self._thread = threading.local()

    def gate(self) -> None:
        if not getattr(self._thread, "passed", False):
            self._thread.passed = True
            self._barrier.wait(timeout=30)

    def table(self, name: str) -> Any:
        real = self._table_factory(name)
        if name != "requests":
            return real
        racing = self

        class Proxy:
            def __getattr__(self, attribute: str) -> Any:
                return getattr(real, attribute)

            def update_item(self, **kwargs: Any) -> Any:
                racing.gate()
                with racing._lock:
                    return real.update_item(**kwargs)

        return Proxy()

    def client(self) -> Any:
        racing = self

        class Proxy:
            def __getattr__(self, attribute: str) -> Any:
                return getattr(racing._client, attribute)

            def update_item(self, **kwargs: Any) -> Any:
                with racing._lock:
                    return racing._client.update_item(**kwargs)

            def transact_write_items(self, **kwargs: Any) -> Any:
                racing.gate()
                with racing._lock:
                    return racing._client.transact_write_items(**kwargs)

        return Proxy()


def race(
    monkeypatch: pytest.MonkeyPatch, seller: Seller, request_id: str, first: dict[str, str], second: dict[str, str]
) -> list[dict[str, Any]]:
    racing = RacingDb(db.table, db.dynamodb_client(), parties=2)
    monkeypatch.setattr(db, "table", racing.table)
    monkeypatch.setattr(db, "dynamodb_client", racing.client)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(decide, seller, request_id, **changes) for changes in (first, second)]
        return [future.result(timeout=60) for future in futures]


def check(answers: list[dict[str, Any]], built: Any, outbox: Outbox) -> None:
    assert [answer["statusCode"] for answer in answers] == [200, 200], [answer["body"] for answer in answers]
    row = stored(built)
    assert row["decision_rounds"] == 2
    assert [record["email_id"] for record in row["emails"]] == [f"{built.request_id}-1", f"{built.request_id}-2"]
    assert [record["status"] for record in row["emails"]] == ["sent", "sent"]
    assert [record["attempts"] for record in row["emails"]] == [1, 1]
    assert len(outbox.messages) == 2 and len(outbox.connections) == 2  # one send per record
    assert sorted(item for record in row["emails"] for item in record["item_ids"]) == ["i1", "i2"]
    bodies = [message.text() for message in outbox.messages]
    assert len(set(bodies)) == 2
    for answer in answers:  # each answer shows the records it could see, never a half-written one
        for record in json_body(answer)["emails"]:
            assert record["status"] in {"pending", "sent"}


def test_two_decisions_at_once_make_two_rounds_and_two_emails(
    monkeypatch: pytest.MonkeyPatch, seller: Seller, outbox: Outbox
) -> None:
    built = two_lines(seller)
    check(race(monkeypatch, seller, built.request_id, {"i1": "refund"}, {"i2": "reject"}), built, outbox)


def test_two_decisions_at_once_when_one_of_them_reopens_a_line(
    monkeypatch: pytest.MonkeyPatch, seller: Seller, outbox: Outbox
) -> None:
    built = two_lines(seller)
    answers = race(monkeypatch, seller, built.request_id, {"i1": "request_more_evidence"}, {"i2": "refund"})
    check(answers, built, outbox)
    assert all(emails_of(answer) for answer in answers)


def test_two_decisions_at_once_on_the_same_line_keep_both_rounds(
    monkeypatch: pytest.MonkeyPatch, seller: Seller, outbox: Outbox
) -> None:
    built = two_lines(seller)
    answers = race(monkeypatch, seller, built.request_id, {"i1": "refund"}, {"i1": "reject"})
    assert [answer["statusCode"] for answer in answers] == [200, 200]
    row = stored(built)
    assert row["decision_rounds"] == 2 and len(row["emails"]) == 2 and len(outbox.messages) == 2
    subjects = sorted(record["subject"] for record in row["emails"])
    assert subjects[0].endswith("đã cập nhật quyết định cho yêu cầu hoàn hàng của bạn")  # the loser recomposed: round 2
    assert subjects[1].endswith("đã xử lý yêu cầu hoàn hàng của bạn")
