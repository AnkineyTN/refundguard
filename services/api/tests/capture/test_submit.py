"""Endpoint 20 (api.md "Gửi yêu cầu (20)"): sending a request for one or more lines. moto and the fake AI only."""

from __future__ import annotations

import base64
import json
import threading
from typing import Any

import pytest

from app import clock, cost, db
from app.ai_client import AiUnavailable, FakeAiClient
from app.pipeline_trigger import RecordingPipelineTrigger
from app.schemas.generated import (
    AiError,
    AiErrorCode,
    AiErrorResponse,
    ComplaintGroup,
    WrongItemKind,
)
from tests.capture.helpers import (
    Shop,
    buyer_call,
    cookie_of,
    make_shop,
    many_lines,
    order_row,
    request_body,
    submit,
)
from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body

pytestmark = pytest.mark.usefixtures("_moto")


def session_row_of(shop: Shop) -> dict[str, Any]:
    request = db.query_by_shop("requests", shop.shop_id, newest_first=True, limit=1)[0]
    row = db.get_item("capture_sessions", {"request_id": request["request_id"]})
    assert row is not None
    return row


def audit_actions(request_id: str) -> list[str]:
    rows = db.table("audit_log").query(
        KeyConditionExpression="request_id = :r", ExpressionAttributeValues={":r": request_id}
    )["Items"]
    return [str(row["action"]) for row in sorted(rows, key=lambda row: str(row["at_event"]))]


def one_request(shop: Shop) -> dict[str, Any]:
    rows = db.query_by_shop("requests", shop.shop_id)
    assert len(rows) == 1
    return rows[0]


# ---------------------------------------------------------------------- 1, 4 and 10 lines


@pytest.mark.parametrize(("lines", "beats"), [(1, 3), (4, 6), (10, 14)])
def test_a_request_gets_ceil_n_over_4_plus_n_plus_1_beats(lines: int, beats: int, fake_ai: FakeAiClient) -> None:
    shop = make_shop(many_lines(lines))
    response = submit(shop)
    assert response["statusCode"] == 201, response["body"]
    body = json_body(response)
    assert_matches_schema("buyer_request_created", body)
    assert body["capture_required"] is True
    assert body["capture_expires_at"] == "2026-11-29T08:30:00Z"
    assert fake_ai.calls["classify"] == 1  # one call for every line

    request = one_request(shop)
    session = db.get_item("capture_sessions", {"request_id": request["request_id"]})
    assert session is not None
    assert len(session["challenge"]["beats"]) == len(session["beats"]) == beats
    assert session["status"] == "open" and session["rev"] == 0 and session["current_index"] == 1
    assert session["expires_at"] == "2026-11-29T08:30:00.000Z"
    assert request["status"] == "capturing"
    assert request["capture_expires_at"] == session["expires_at"]
    assert [item["item_id"] for item in request["items"]] == shop.item_ids


def test_the_request_row_and_the_session_row_follow_data_md(fake_ai: FakeAiClient) -> None:
    shop = make_shop()
    response = submit(shop, ["i1", "i3"])
    assert response["statusCode"] == 201
    request = one_request(shop)
    assert request["order_code"] == shop.order_code
    assert request["buyer_name"] == "Trần Văn Minh" and request["buyer_email"] == "minh.tran@example.com"
    assert len(request["client_ip_hash"]) == 32 and "203.0.113.9" not in request["client_ip_hash"]
    assert request["classification_source"] == "model" and request["prompt_version"] == "classify-v1"
    assert request["assess_tier"] == "strong"
    # 2 x B x 500 + n x 25000, with n = 2 and B = 1 + 2 + 1
    assert request["cost_estimate_micros"] == 2 * 4 * 500 + 2 * 25_000
    assert request["label"] is None and request["trust_score"] is None and request["capture"] == []
    assert request["frames_deleted"] is False and request["is_sample"] is False
    assert request["created_at"] == request["updated_at"] == "2026-11-29T08:00:00.000Z"
    first, second = request["items"]
    assert first["item_id"] == "i1" and first["product_name"] == "Cốc gốm men lam" and first["price_vnd"] == 120_000
    assert first["complaint_text"] and first["verdict"] is None and first["label"] is None
    assert first["classification"]["group"] == "physical_damage" and second["item_id"] == "i3"

    session = db.get_item("capture_sessions", {"request_id": request["request_id"]})
    assert session is not None
    assert session["shop_id"] == shop.shop_id and len(session["device_nonce"]) >= 16
    assert [beat["status"] for beat in session["beats"]] == ["pending"] * 4
    assert session["ttl"] > 1_700_000_000


def test_the_response_sets_the_buyer_cookie() -> None:
    shop = make_shop()
    response = submit(shop)
    header = response["cookies"][0]
    assert header.startswith("tk_buyer=")
    assert {"HttpOnly", "Secure", "SameSite=Lax", "Path=/api/buyer", "Max-Age=1800"} <= {
        part.strip() for part in header.split(";")[1:]
    }
    payload_part = cookie_of(response).split(".")[0]
    padded = payload_part + "=" * (-len(payload_part) % 4)
    claims = json.loads(base64.urlsafe_b64decode(padded))
    row = session_row_of(shop)
    assert claims["typ"] == "buyer" and claims["shop_id"] == shop.shop_id
    assert claims["request_id"] == row["request_id"]
    assert claims["exp"] - clock.epoch_s() == 30 * 60
    assert claims["dev"] == row["device_nonce"]


def test_a_duplicate_item_id_is_a_400_and_calls_no_model(fake_ai: FakeAiClient) -> None:
    shop = make_shop()
    response = submit(shop, ["i1", "i2", "i1"])
    assert response["statusCode"] == 400 and error_code(response) == "validation_failed"
    assert json_body(response)["error"]["details"]["fields"][0]["field"] == "items.2.item_id"
    assert fake_ai.total_calls == 0


def test_an_item_that_is_not_a_line_of_the_order_is_a_422(fake_ai: FakeAiClient) -> None:
    shop = make_shop()
    response = submit(shop, ["i1", "i9"])
    assert response["statusCode"] == 422 and error_code(response) == "item_not_in_order"
    assert fake_ai.total_calls == 0
    assert order_row(shop)["active_requests"] == {}  # nothing was locked
    # It is not a wrong order code: the IP still has all of its places.
    for _ in range(6):
        assert submit(shop, ["i1", "i9"])["statusCode"] == 422


def test_a_line_that_already_has_a_request_is_a_409(fake_ai: FakeAiClient) -> None:
    shop = make_shop()
    assert submit(shop, ["i2"])["statusCode"] == 201
    assert fake_ai.calls["classify"] == 1
    response = submit(shop, ["i1", "i2"])
    assert response["statusCode"] == 409 and error_code(response) == "request_exists"
    assert fake_ai.calls["classify"] == 1  # still one: the second submit never reached the model
    assert list(order_row(shop)["active_requests"]) == ["i2"]


def test_the_same_order_takes_a_second_request_for_the_other_lines() -> None:
    shop = make_shop()
    assert submit(shop, ["i1", "i2"])["statusCode"] == 201
    assert submit(shop, ["i3", "i4"])["statusCode"] == 201
    locks = order_row(shop)["active_requests"]
    assert sorted(locks) == ["i1", "i2", "i3", "i4"]
    assert len(set(locks.values())) == 2 and locks["i1"] == locks["i2"] and locks["i3"] == locks["i4"]
    assert len(db.query_by_shop("requests", shop.shop_id)) == 2


class _SerialTransactions:
    """A DynamoDB client whose `transact_write_items` waits for the rival thread, then runs one at a time.

    moto rolls a failed transaction back by restoring a copy of every table taken before it began, so two
    transactions running at once in moto can erase each other's writes. Real DynamoDB does not; the barrier
    keeps the race (both threads have read the order as free before either writes) and the lock keeps moto sane.
    """

    def __init__(self, client: Any, parties: int) -> None:
        self._client = client
        self._barrier = threading.Barrier(parties)
        self._lock = threading.Lock()

    def transact_write_items(self, **kwargs: Any) -> Any:
        self._barrier.wait(timeout=30)
        with self._lock:
            return self._client.transact_write_items(**kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)


def test_two_requests_for_one_line_at_once_leave_exactly_one_winner(monkeypatch: pytest.MonkeyPatch) -> None:
    shop = make_shop()
    serial = _SerialTransactions(db.dynamodb_client(), parties=2)
    monkeypatch.setattr(db, "dynamodb_client", lambda: serial)
    results: list[int] = []

    def send(item_ids: list[str]) -> None:
        results.append(int(submit(shop, item_ids)["statusCode"]))

    threads = [threading.Thread(target=send, args=(["i1", "i2"],)), threading.Thread(target=send, args=(["i2", "i3"],))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [201, 409]
    assert len(db.query_by_shop("requests", shop.shop_id)) == 1
    locks = order_row(shop)["active_requests"]
    assert len(set(locks.values())) == 1  # the loser locked nothing


def test_the_transaction_refuses_a_line_taken_between_the_check_and_the_write(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    """The read of the order says "free", then a rival takes the line: the conditional write is what decides."""
    shop = make_shop()
    from app import buyer_requests

    original = buyer_requests._classify

    def classify_then_rival(*args: Any, **kwargs: Any) -> Any:
        answer = original(*args, **kwargs)
        db.table("orders").update_item(
            Key={"shop_id": shop.shop_id, "order_code": shop.order_code},
            UpdateExpression="SET active_requests.#i = :r",
            ExpressionAttributeNames={"#i": "i2"},
            ExpressionAttributeValues={":r": "01KB2Y3J6Q8W4N5T7V9XAC0DEF"},
        )
        return answer

    monkeypatch.setattr(buyer_requests, "_classify", classify_then_rival)
    response = submit(shop, ["i1", "i2"])
    assert response["statusCode"] == 409 and error_code(response) == "request_exists"
    assert db.query_by_shop("requests", shop.shop_id) == []
    assert "i1" not in order_row(shop)["active_requests"]


def test_the_label_of_a_line_is_the_product_name(fake_ai: FakeAiClient) -> None:
    shop = make_shop()
    assert submit(shop, ["i1"])["statusCode"] == 201
    assert submit(shop, ["i2"])["statusCode"] == 201
    first, second = fake_ai.requests["classify"]
    assert first.input.items[0].item_label == first.input.items[0].product_name == "Cốc gốm men lam"
    assert second.input.items[0].item_label == second.input.items[0].product_name == "Bát sứ trắng"


def test_one_request_can_hold_several_lines_and_every_label_is_a_bare_name(fake_ai: FakeAiClient) -> None:
    shop = make_shop(quantities=[3, 1, 2, 1])
    assert submit(shop, ["i1", "i2", "i3"])["statusCode"] == 201
    labels = [item.item_label for item in fake_ai.requests["classify"][0].input.items]
    assert labels == ["Cốc gốm men lam", "Bát sứ trắng", "Đĩa gốm"]
    assert not any("(món" in label for label in labels)
    # the whole order: 3 x 120000 + 120000 + 2 x 120000 + 120000
    assert fake_ai.requests["classify"][0].input.order_value_vnd == 840_000


def test_a_line_with_a_quantity_is_one_unit_and_the_row_keeps_quantity_and_line_value() -> None:
    shop = make_shop(["Bánh"], quantities=[3], price=25_000)
    response = submit(shop)
    assert response["statusCode"] == 201, response["body"]
    request = one_request(shop)
    (item,) = request["items"]
    assert item["quantity"] == 3 and item["price_vnd"] == 25_000 and item["line_value_vnd"] == 75_000
    session = session_row_of(shop)
    assert len(session["units"]) == 1 and len(session["beats"]) == 3  # one line: 3 beats
    assert session["units"][0]["item_label"] == "Bánh"


def test_a_line_of_an_old_order_without_quantity_counts_as_one() -> None:
    shop = make_shop()
    db.table("orders").update_item(
        Key={"shop_id": shop.shop_id, "order_code": shop.order_code},
        UpdateExpression="SET #i = :items",
        ExpressionAttributeNames={"#i": "items"},
        ExpressionAttributeValues={
            ":items": [
                {key: value for key, value in line.items() if key not in ("quantity", "line_value_vnd")}
                for line in order_row(shop)["items"]
            ]
        },
    )
    assert submit(shop, ["i1"])["statusCode"] == 201
    (item,) = one_request(shop)["items"]
    assert item["quantity"] == 1 and item["line_value_vnd"] == item["price_vnd"]


def test_the_order_is_marked_has_requests_after_a_request(fake_ai: FakeAiClient) -> None:
    shop = make_shop()
    assert order_row(shop)["has_requests"] is False
    assert submit(shop, ["i1"])["statusCode"] == 201
    assert order_row(shop)["has_requests"] is True


def test_a_request_of_group_c_lines_only_also_marks_the_order(fake_ai: FakeAiClient) -> None:
    shop = make_shop(["Bánh"], quantities=[3])
    fake_ai.groups["i1"] = ComplaintGroup.not_verifiable
    assert submit(shop)["statusCode"] == 201
    assert order_row(shop)["has_requests"] is True
    (item,) = one_request(shop)["items"]
    assert item["quantity"] == 3 and item["line_value_vnd"] == 3 * 120_000


def test_a_failed_submit_leaves_has_requests_false(fake_ai: FakeAiClient) -> None:
    shop = make_shop()
    assert submit(shop, ["i1", "i9"])["statusCode"] == 422  # item_not_in_order
    assert submit(shop, ["i1", "i1"])["statusCode"] == 400
    fake_ai.fail_next("classify", AiUnavailable("down"))
    assert submit(shop, ["i1"])["statusCode"] == 502
    set_cost(1_200_000)
    assert submit(shop, ["i1"])["statusCode"] == 503
    assert order_row(shop)["has_requests"] is False


def test_a_409_leaves_has_requests_as_it_was(fake_ai: FakeAiClient) -> None:
    shop = make_shop()
    assert submit(shop, ["i2"])["statusCode"] == 201
    assert submit(shop, ["i1", "i2"])["statusCode"] == 409
    assert order_row(shop)["has_requests"] is True  # the first request set it; the refused one changed nothing
    assert list(order_row(shop)["active_requests"]) == ["i2"]


def test_a_complaint_goes_to_the_model_as_data_for_its_own_line(fake_ai: FakeAiClient) -> None:
    shop = make_shop()
    body = request_body(["i1", "i3"], order_code=shop.order_code)
    body["items"][1]["complaint_text"] = "Giao nhầm màu, tôi đặt màu xanh."
    response = buyer_call("POST", f"/api/buyer/shops/{shop.shop_id}/requests", body=body)
    assert response["statusCode"] == 201
    sent = fake_ai.requests["classify"][0].input.items
    assert [item.item_id for item in sent] == ["i1", "i3"]
    assert sent[1].complaint_text == "Giao nhầm màu, tôi đặt màu xanh."


# --------------------------------------------------------------------------- group (c) only


def test_when_every_line_is_not_verifiable_nothing_is_captured(
    fake_ai: FakeAiClient, trigger: RecordingPipelineTrigger
) -> None:
    shop = make_shop()
    for item_id in shop.item_ids:
        fake_ai.groups[item_id] = ComplaintGroup.not_verifiable
    response = submit(shop)
    assert response["statusCode"] == 201
    body = json_body(response)
    assert_matches_schema("buyer_request_created", body)
    assert body == {"capture_required": False, "capture_expires_at": None}
    assert "cookies" not in response
    request = one_request(shop)
    assert request["status"] == "ready" and request["label"] == "not_photo_verified"
    assert request["trust_score"] is None and request["assess_tier"] is None
    assert [item["label"] for item in request["items"]] == ["not_photo_verified"] * 4
    assert db.table("capture_sessions").scan()["Items"] == []
    assert trigger.invocations == []
    assert len(order_row(shop)["active_requests"]) == 4  # the lines are still locked


def test_a_mixed_request_labels_the_unverifiable_line_at_once(fake_ai: FakeAiClient) -> None:
    shop = make_shop()
    fake_ai.groups["i2"] = ComplaintGroup.not_verifiable
    fake_ai.groups["i3"] = ComplaintGroup.wrong_item
    fake_ai.wrong_item_kinds["i3"] = WrongItemKind.color
    assert submit(shop, ["i1", "i2", "i3"])["statusCode"] == 201
    request = one_request(shop)
    assert request["status"] == "capturing" and request["label"] is None
    assert [item["label"] for item in request["items"]] == [None, "not_photo_verified", None]
    session = db.get_item("capture_sessions", {"request_id": request["request_id"]})
    assert session is not None
    assert [unit["item_id"] for unit in session["units"]] == ["i1", "i3"]
    assert len(session["beats"]) == 4  # n = 2: ceil(2/4) + 2 + 1


# ------------------------------------------------------------------------------- daily cost cap


def set_cost(micros: int) -> None:
    db.table("counters").put_item(Item={"counter_key": cost.counter_key(), "cost_usd_micros": micros, "llm_calls": 1})


def test_at_the_hard_cap_the_request_is_refused_before_any_model_call(fake_ai: FakeAiClient) -> None:
    shop = make_shop()
    set_cost(1_200_000)  # DAILY_COST_HARD_USD = 1.2
    response = submit(shop)
    assert response["statusCode"] == 503 and error_code(response) == "daily_cap_reached"
    assert fake_ai.total_calls == 0
    assert order_row(shop)["active_requests"] == {}


def test_just_under_the_hard_cap_is_accepted_with_the_fast_tier() -> None:
    shop = make_shop()
    set_cost(1_199_999)
    assert submit(shop)["statusCode"] == 201
    assert one_request(shop)["assess_tier"] == "fast"


def test_an_estimate_above_the_soft_cap_picks_the_fast_tier() -> None:
    shop = make_shop(many_lines(1))
    # 1 line: 2 x 3 x 500 + 25000 = 28000. Today's cost + 28000 must pass 0.9 USD.
    set_cost(900_000 - 28_000 + 1)
    assert submit(shop)["statusCode"] == 201
    request = one_request(shop)
    assert request["assess_tier"] == "fast"
    assert request["cost_estimate_micros"] == 2 * 3 * 500 + 1_500


def test_an_estimate_that_fits_under_the_soft_cap_picks_the_strong_tier() -> None:
    shop = make_shop(many_lines(1))
    set_cost(900_000 - 28_000 - 243)  # the 243 of the classify call itself
    assert submit(shop)["statusCode"] == 201
    assert one_request(shop)["assess_tier"] == "strong"


def test_the_estimate_follows_the_cost_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COST_EST_CHECK_BEAT_MICROS", "1000")
    monkeypatch.setenv("COST_EST_ASSESS_STRONG_MICROS", "40000")
    shop = make_shop(many_lines(1))
    assert submit(shop)["statusCode"] == 201
    assert one_request(shop)["cost_estimate_micros"] == 2 * 3 * 1000 + 40_000


# -------------------------------------------------------------------------------- the model's cost


def test_the_cost_of_classify_is_counted(fake_ai: FakeAiClient) -> None:
    shop = make_shop()
    fake_ai.cost_micros["classify"] = 777
    assert submit(shop)["statusCode"] == 201
    counter = db.get_item("counters", {"counter_key": cost.counter_key()})
    assert counter is not None and counter["cost_usd_micros"] == 777 and counter["llm_calls"] == 1
    assert cost.today_micros() == 777


def test_a_failed_classify_call_still_counts_its_cost(fake_ai: FakeAiClient) -> None:
    shop = make_shop()
    usage = AiErrorResponse.model_validate(
        {
            "schema_version": "1.0",
            "error": {
                "code": "internal_error",
                "message": "boom",
                "llm_usage": [
                    {
                        "task": "classify",
                        "tier": "fast",
                        "provider": "anthropic",
                        "model": "claude-haiku-5-5",
                        "attempt": 1,
                        "input_tokens": 10,
                        "output_tokens": 0,
                        "latency_ms": 5,
                        "cost_usd_micros": 99,
                        "ok": False,
                        "error_code": "llm_timeout",
                    }
                ],
            },
        }
    )
    fake_ai.fail_next("classify", usage)
    response = submit(shop)
    assert response["statusCode"] == 502 and error_code(response) == "ai_unavailable"
    assert cost.today_micros() == 99
    assert order_row(shop)["active_requests"] == {}


def test_when_the_ai_function_cannot_be_called_the_answer_is_502_and_nothing_is_locked(fake_ai: FakeAiClient) -> None:
    shop = make_shop()
    fake_ai.fail_next("classify", AiUnavailable("down"))
    response = submit(shop)
    assert response["statusCode"] == 502 and error_code(response) == "ai_unavailable"
    assert order_row(shop)["active_requests"] == {} and db.query_by_shop("requests", shop.shop_id) == []
    assert submit(shop)["statusCode"] == 201  # the buyer can send again


def test_an_answer_for_other_lines_than_asked_is_refused(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    shop = make_shop()
    original = fake_ai.classify

    def wrong_ids(request: Any) -> Any:
        answer: Any = original(request)
        answer.classification.items.reverse()
        return answer

    monkeypatch.setattr(fake_ai, "classify", wrong_ids)
    response = submit(shop, ["i1", "i2"])
    assert response["statusCode"] == 502 and error_code(response) == "ai_unavailable"


def test_a_model_error_code_is_not_special(fake_ai: FakeAiClient) -> None:
    """ai.md: bad_input and internal_error are 502; the model errors never arrive because the AI package falls back."""
    shop = make_shop()
    failure = AiErrorResponse(
        schema_version="1.0", error=AiError(code=AiErrorCode.bad_input, message="x", llm_usage=[])
    )
    fake_ai.fail_next("classify", failure)
    assert submit(shop)["statusCode"] == 502


# ------------------------------------------------------------------------------------ the guards


def test_a_wrong_order_code_is_a_404_and_uses_up_a_place(fake_ai: FakeAiClient) -> None:
    shop = make_shop()
    body = request_body(["i1"], order_code="DH-NOPE00")
    for _ in range(5):
        response = buyer_call("POST", f"/api/buyer/shops/{shop.shop_id}/requests", body=body)
        assert response["statusCode"] == 404 and error_code(response) == "order_not_found"
    locked = buyer_call("POST", f"/api/buyer/shops/{shop.shop_id}/requests", body=body)
    assert locked["statusCode"] == 429 and error_code(locked) == "lookup_locked"
    assert fake_ai.total_calls == 0


def test_a_right_order_code_gives_its_place_back() -> None:
    shop = make_shop(many_lines(10))
    for number in range(10):
        assert submit(shop, [f"i{number + 1}"])["statusCode"] == 201  # never locked: each right code is returned


def test_the_order_code_is_normalized() -> None:
    shop = make_shop()
    response = submit(shop, ["i1"], order_code="  dh-7k2q9m ")
    assert response["statusCode"] == 201


def test_another_shop_does_not_see_the_order(fake_ai: FakeAiClient) -> None:
    shop = make_shop()
    response = buyer_call(
        "POST", "/api/buyer/shops/zzzzzzzz/requests", body=request_body(["i1"], order_code=shop.order_code)
    )
    assert response["statusCode"] == 404
    assert fake_ai.total_calls == 0


def test_a_body_that_does_not_fit_the_schema_is_a_400() -> None:
    shop = make_shop()
    body = request_body(["i1"], order_code=shop.order_code)
    body["consent"] = False
    response = buyer_call("POST", f"/api/buyer/shops/{shop.shop_id}/requests", body=body)
    assert response["statusCode"] == 400 and error_code(response) == "validation_failed"


# ------------------------------------------------------------------------ audit log and logs


def test_the_audit_log_has_the_creation_lines_and_no_personal_data() -> None:
    shop = make_shop()
    assert submit(shop)["statusCode"] == 201
    request = one_request(shop)
    assert audit_actions(request["request_id"]) == ["request_created", "request_classified"]
    rows = db.table("audit_log").scan()["Items"]
    text = " ".join(str(row) for row in rows)
    assert "Trần Văn Minh" not in text and "minh.tran" not in text


def test_nothing_personal_reaches_the_logs(caplog: pytest.LogCaptureFixture) -> None:
    shop = make_shop()
    with caplog.at_level("INFO"):
        assert submit(shop)["statusCode"] == 201
        assert submit(shop, ["i1"])["statusCode"] == 409
    text = caplog.text
    for secret in ("Trần Văn Minh", "minh.tran", "mẻ miệng", "tk_buyer"):
        assert secret not in text
