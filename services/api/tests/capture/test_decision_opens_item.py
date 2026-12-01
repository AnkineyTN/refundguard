"""C2h: the seller's decision `request_more_evidence` opens the item again for the buyer (api.md endpoints 15, 16, 19, 20).

The requests are made by the real endpoint (20), so the locks on the order are the real ones.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from boto3.dynamodb.conditions import Key

from app import db, inbox
from tests.capture.helpers import Shop, make_shop, order_row, submit
from tests.catalog_helpers import lookup
from tests.events import error_code, json_body
from tests.extra_beat.helpers import SerialTransactions
from tests.seller_helpers import call

pytestmark = pytest.mark.usefixtures("_moto")

OPENED = "Món được mở lại để người mua gửi yêu cầu mới."


def send(shop: Shop, item_ids: Sequence[str], *, status: str = "ready") -> str:
    """Endpoint (20) for `item_ids`, then the assessment is faked by setting the status. Returns the `request_id`."""
    response = submit(shop, list(item_ids))
    assert response["statusCode"] == 201, response["body"]
    request_id = str(order_row(shop)["active_requests"][item_ids[0]])
    db.table("requests").update_item(
        Key={"shop_id": shop.shop_id, "request_id": request_id},
        UpdateExpression="SET #s = :s",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":s": status},
    )
    return request_id


def decide(shop: Shop, request_id: str, **decisions: str) -> dict[str, Any]:
    """`decide(shop, rid, i1="refund", i2="request_more_evidence")`."""
    items = [{"item_id": item_id, "decision": decision, "note": None} for item_id, decision in decisions.items()]
    return call("POST", f"/api/seller/requests/{request_id}/decision", body={"items": items}, cookie=shop.seller.cookie)


def reopen(shop: Shop, request_id: str) -> dict[str, Any]:
    return call("POST", f"/api/seller/requests/{request_id}/reopen", cookie=shop.seller.cookie)


def locks(shop: Shop) -> dict[str, str]:
    return dict(order_row(shop)["active_requests"])


def status_of(shop: Shop, request_id: str) -> str:
    row = db.get_item("requests", {"shop_id": shop.shop_id, "request_id": request_id})
    assert row is not None
    return str(row["status"])


def decision_lines(request_id: str) -> list[str]:
    page = db.table("audit_log").query(KeyConditionExpression=Key("request_id").eq(request_id))
    return [str(row["detail_vi"]) for row in page["Items"] if row["action"] == "decision_recorded"]


def together(monkeypatch: pytest.MonkeyPatch, *calls: Callable[[], dict[str, Any]]) -> list[dict[str, Any]]:
    """Run `calls` at once; every `transact_write_items` waits for the others (the Q01 device)."""
    serial = SerialTransactions(db.dynamodb_client(), parties=len(calls))
    monkeypatch.setattr(db, "dynamodb_client", lambda: serial)
    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        futures = [pool.submit(call_) for call_ in calls]
        return [future.result(timeout=60) for future in futures]


def test_one_item_is_opened_and_the_buyer_can_send_a_new_request() -> None:
    shop = make_shop(("Cốc",))
    old = send(shop, ["i1"])
    assert lookup(shop.shop_id, shop.order_code)["statusCode"] == 409  # the only line is taken

    response = decide(shop, old, i1="request_more_evidence")
    assert response["statusCode"] == 200, response["body"]

    assert locks(shop) == {}
    assert json_body(response)["status"] == "ready"  # not `reopened`
    assert status_of(shop, old) == "ready"
    assert order_row(shop)["has_requests"] is True
    seen = lookup(shop.shop_id, shop.order_code)
    assert seen["statusCode"] == 200, seen["body"]
    assert [(item["item_id"], item["has_active_request"]) for item in json_body(seen)["items"]] == [("i1", False)]

    assert submit(shop, ["i1"])["statusCode"] == 201
    new = locks(shop)["i1"]
    assert new != old
    assert status_of(shop, old) == "ready"  # the old request stays in the inbox


def test_the_log_line_of_the_opened_item_says_so() -> None:
    shop = make_shop(("Cốc", "Bát"))
    request_id = send(shop, ["i1", "i2"])
    assert decide(shop, request_id, i1="refund", i2="request_more_evidence")["statusCode"] == 200
    lines = decision_lines(request_id)
    assert len(lines) == 2
    assert [OPENED in line for line in lines if "Hoàn tiền" in line] == [False]
    assert [OPENED in line for line in lines if "Xin thêm bằng chứng" in line] == [True]
    log = json_body(call("GET", f"/api/seller/requests/{request_id}", cookie=shop.seller.cookie))["log"]
    assert sum(OPENED in str(entry["detail_vi"]) for entry in log) == 1


def test_only_the_item_asked_for_more_evidence_is_opened() -> None:
    shop = make_shop(("Cốc", "Bát"))
    old = send(shop, ["i1", "i2"])
    assert decide(shop, old, i1="refund", i2="request_more_evidence")["statusCode"] == 200
    assert locks(shop) == {"i1": old}

    taken = submit(shop, ["i1"])
    assert taken["statusCode"] == 409
    assert error_code(taken) == "request_exists"
    assert submit(shop, ["i2"])["statusCode"] == 201


def test_deciding_again_does_not_lock_the_item_again_nor_touch_the_new_request() -> None:
    shop = make_shop(("Cốc", "Bát"))
    old = send(shop, ["i1", "i2"])
    assert decide(shop, old, i2="request_more_evidence")["statusCode"] == 200
    assert decide(shop, old, i2="refund")["statusCode"] == 200  # before any new request: still not locked
    assert locks(shop) == {"i1": old}

    assert decide(shop, old, i2="request_more_evidence")["statusCode"] == 200  # nothing to open: no error
    new = send(shop, ["i2"])
    assert locks(shop) == {"i1": old, "i2": new}

    assert decide(shop, old, i2="refund")["statusCode"] == 200
    assert decide(shop, old, i2="request_more_evidence")["statusCode"] == 200
    assert locks(shop) == {"i1": old, "i2": new}  # the lock of the new request is not removed
    assert status_of(shop, old) == "ready" and status_of(shop, new) == "ready"
    assert sum(OPENED in line for line in decision_lines(old)) == 1  # only the first decision opened anything


def test_reopening_the_old_request_keeps_the_lock_of_the_new_one() -> None:
    shop = make_shop(("Cốc", "Bát"))
    old = send(shop, ["i1", "i2"])
    assert decide(shop, old, i2="request_more_evidence")["statusCode"] == 200
    new = send(shop, ["i2"])

    response = reopen(shop, old)
    assert response["statusCode"] == 200, response["body"]
    assert status_of(shop, old) == "reopened"
    assert locks(shop) == {"i2": new}  # i1 freed, i2 is the new request's
    assert status_of(shop, new) == "ready"


def test_reopening_when_no_lock_is_left_only_marks_the_request() -> None:
    shop = make_shop(("Cốc",))
    old = send(shop, ["i1"])
    assert decide(shop, old, i1="request_more_evidence")["statusCode"] == 200
    new = send(shop, ["i1"])
    assert reopen(shop, old)["statusCode"] == 200
    assert status_of(shop, old) == "reopened"
    assert locks(shop) == {"i1": new}
    assert reopen(shop, old)["statusCode"] == 409


def test_a_needs_human_request_opens_the_item_too() -> None:
    shop = make_shop(("Cốc",))
    request_id = send(shop, ["i1"], status="needs_human")
    assert decide(shop, request_id, i1="request_more_evidence")["statusCode"] == 200
    assert locks(shop) == {}
    assert status_of(shop, request_id) == "needs_human"


def test_two_decisions_at_once_open_the_item_once(monkeypatch: pytest.MonkeyPatch) -> None:
    shop = make_shop(("Cốc",))
    request_id = send(shop, ["i1"])
    answers = together(
        monkeypatch,
        lambda: decide(shop, request_id, i1="request_more_evidence"),
        lambda: decide(shop, request_id, i1="request_more_evidence"),
    )
    assert [answer["statusCode"] for answer in answers] == [200, 200], [a["body"] for a in answers]
    assert locks(shop) == {}
    assert status_of(shop, request_id) == "ready"
    assert sum(OPENED in line for line in decision_lines(request_id)) == 1  # only the writer that removed the lock


def test_a_decision_and_a_reopen_at_once_end_in_one_consistent_state(monkeypatch: pytest.MonkeyPatch) -> None:
    shop = make_shop(("Cốc", "Bát"))
    request_id = send(shop, ["i1", "i2"])
    answers = together(
        monkeypatch,
        lambda: decide(shop, request_id, i2="request_more_evidence"),
        lambda: reopen(shop, request_id),
    )
    codes = [answer["statusCode"] for answer in answers]
    assert 500 not in codes
    assert codes[1] == 200  # the reopen always works: it frees what is still the request's
    assert status_of(shop, request_id) == "reopened"
    assert locks(shop) == {}
    if codes[0] == 409:
        assert error_code(answers[0]) == "invalid_state"


def test_a_decision_racing_a_new_request_never_removes_the_new_lock(monkeypatch: pytest.MonkeyPatch) -> None:
    """The decision read the lock as its own; the new request took the line before the write. The write is cancelled,
    the order is read again and the lock of the new request stays."""
    shop = make_shop(("Cốc", "Bát"))
    old = send(shop, ["i1", "i2"])
    assert decide(shop, old, i2="request_more_evidence")["statusCode"] == 200
    new = send(shop, ["i2"])

    real = inbox._still_locked
    calls: list[int] = []

    def stale(shop_id: str, request_id: str, order_code: str, item_ids: Sequence[str]) -> list[str]:
        calls.append(1)
        if len(calls) == 1:
            return list(item_ids)  # the first read is from before the new request took the line
        return real(shop_id, request_id, order_code, item_ids)

    monkeypatch.setattr(inbox, "_still_locked", stale)
    response = decide(shop, old, i2="request_more_evidence")
    assert response["statusCode"] == 200, response["body"]
    assert len(calls) == 2  # cancelled by the condition, read again
    assert locks(shop) == {"i1": old, "i2": new}
    assert sum(OPENED in line for line in decision_lines(old)) == 1  # the lock was not ours: nothing was opened
