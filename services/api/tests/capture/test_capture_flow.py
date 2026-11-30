"""Endpoints 21 and 24 to 26 (api.md "Luồng chụp"): beats, clock, uploads, checks and the end of a session."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest

from app import cost, db, inbox
from app.ai_client import AiUnavailable, FakeAiClient
from app.capture_session import frame_key
from app.pipeline_trigger import RecordingPipelineTrigger
from app.schemas.generated import AiErrorResponse, BeatCheckOutcome, CaptureBeatView
from tests.capture.helpers import (
    AWAITS_C3C,
    CAPTURE_META,
    Started,
    buyer_call,
    complete,
    get_session,
    make_shop,
    many_lines,
    next_beat,
    order_row,
    play,
    play_all,
    put_frames,
    request_row,
    session_row,
    start,
    submit,
    upload_urls,
)
from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body
from tests.fake_clock import FakeClock

pytestmark = pytest.mark.usefixtures("_moto")

AI_DOWN = AiUnavailable("down")


def audit_actions(request_id: str) -> list[str]:
    rows = db.table("audit_log").query(
        KeyConditionExpression="request_id = :r", ExpressionAttributeValues={":r": request_id}
    )["Items"]
    return [str(row["action"]) for row in sorted(rows, key=lambda row: str(row["at_event"]))]


@pytest.fixture
def one_line() -> Started:
    return start(make_shop(many_lines(1)))


@pytest.fixture
def four_lines() -> Started:
    return start(make_shop(many_lines(4)))


# --------------------------------------------------------------------------------------- the session


def test_a_new_session_shows_every_beat_pending_and_no_current_beat(four_lines: Started) -> None:
    response = get_session(four_lines)
    assert response["statusCode"] == 200
    body = json_body(response)
    assert_matches_schema("buyer_session", body)
    assert body["status"] == "open" and body["current_beat"] is None
    assert body["beats"] == [{"index": index, "status": "pending"} for index in range(1, 7)]
    assert body["capture_expires_at"].startswith("2026-11-29T08:30:00")


def test_the_session_needs_the_buyer_cookie() -> None:
    assert buyer_call("GET", "/api/buyer/session")["statusCode"] == 401
    assert error_code(buyer_call("GET", "/api/buyer/session", cookie="forged.value")) == "unauthenticated"


def test_a_seller_cookie_is_not_a_buyer_cookie(one_line: Started) -> None:
    from app.main import handler
    from tests.events import api_event

    event = api_event("GET", "/api/buyer/session", cookies=[f"tk_seller={one_line.shop.seller.cookie}"])
    assert handler(event, None)["statusCode"] == 401


def _signed(**claims: Any) -> str:
    from app import clock
    from app.session import issue
    from app.signing_key import get_signing_key

    return issue("buyer", claims, ttl_s=1800, key=get_signing_key(), now_s=clock.epoch_s())


def test_a_cookie_signed_for_another_request_finds_no_session(one_line: Started) -> None:
    from app import clock
    from app.ids import new_ulid

    # properly signed, but the request has no session
    unknown = _signed(shop_id=one_line.shop.shop_id, request_id=new_ulid(clock.epoch_s() * 1000), dev="d" * 22)
    response = buyer_call("GET", "/api/buyer/session", cookie=unknown)
    assert response["statusCode"] == 401 and error_code(response) == "unauthenticated"
    # properly signed, the session exists, but it belongs to another shop
    other_shop = make_shop(many_lines(1), order_code="DH-OTHER1").shop_id
    foreign = _signed(shop_id=other_shop, request_id=one_line.request_id, dev=session_row(one_line)["device_nonce"])
    for response in (
        buyer_call("GET", "/api/buyer/session", cookie=foreign),
        buyer_call("POST", "/api/buyer/session/beats/next", body={"camera_ready": True}, cookie=foreign),
    ):
        assert response["statusCode"] == 401 and error_code(response) == "unauthenticated"
    assert session_row(one_line)["beats"][0]["attempts"] == []  # nothing was started
    assert get_session(one_line)["statusCode"] == 200  # the real cookie still works


def test_the_session_is_gone_after_30_minutes(one_line: Started, fake_clock: FakeClock) -> None:
    fake_clock.advance(30 * 60 + 1)
    for response in (get_session(one_line), next_beat(one_line), upload_urls(one_line, 1), complete(one_line, 1, 1)):
        assert response["statusCode"] == 410 and error_code(response) == "session_expired"
    assert session_row(one_line)["status"] == "expired"
    assert request_row(one_line)["status"] == "capture_expired"
    assert "capture_expired" in audit_actions(one_line.request_id)


def test_a_session_that_ran_out_is_expired_even_with_a_cookie_that_still_lives(
    one_line: Started, fake_clock: FakeClock
) -> None:
    db.table("capture_sessions").update_item(
        Key={"request_id": one_line.request_id},
        UpdateExpression="SET expires_at = :e",
        ExpressionAttributeValues={":e": "2026-11-29T08:00:00.000Z"},
    )
    assert error_code(get_session(one_line)) == "session_expired"


# ----------------------------------------------------------------------------------------- next beat


def test_camera_ready_must_be_true(one_line: Started) -> None:
    response = buyer_call("POST", "/api/buyer/session/beats/next", body={"camera_ready": False}, cookie=one_line.cookie)
    assert response["statusCode"] == 400
    assert json_body(get_session(one_line))["current_beat"] is None


def test_the_first_beat_is_shown_with_a_clock_of_20_seconds(one_line: Started, fake_clock: FakeClock) -> None:
    fake_clock.advance(3)
    response = next_beat(one_line)
    assert response["statusCode"] == 200
    view = json_body(response)
    assert_matches_schema("beat_view", view)
    assert view["index"] == 1 and view["role"] == "overview" and view["attempt"] == 1 and view["max_attempts"] == 2
    assert view["time_limit_s"] == 20
    assert view["issued_at"].startswith("2026-11-29T08:00:03")
    assert view["deadline_at"].startswith("2026-11-29T08:00:23")
    assert view["server_now"].startswith("2026-11-29T08:00:03")
    assert view["product_names"] == ["Món 1"] and view["item_labels"] == ["Món 1"]
    assert "Món 1" in view["instruction_vi"]


def test_calling_again_while_the_beat_runs_gives_the_same_beat(one_line: Started, fake_clock: FakeClock) -> None:
    first = json_body(next_beat(one_line))
    fake_clock.advance(8)
    again = json_body(next_beat(one_line))
    assert again["index"] == 1 and again["attempt"] == 1
    assert again["issued_at"] == first["issued_at"] and again["deadline_at"] == first["deadline_at"]
    assert again["server_now"] != first["server_now"]
    session = json_body(get_session(one_line))
    assert session["current_beat"]["index"] == 1
    assert [beat["status"] for beat in session["beats"]] == ["issued", "pending", "pending"]
    assert session_row(one_line)["rev"] == 1  # the repeat wrote nothing


def test_the_next_beat_is_shown_only_after_the_previous_is_done(four_lines: Started) -> None:
    roles = []
    for _ in range(6):
        response = play(four_lines)
        assert response["statusCode"] == 200
        roles.append(json_body(response)["index"])
    assert roles == [1, 2, 3, 4, 5, 6]


def test_the_beat_sequence_has_overviews_closeups_and_a_last_rotate() -> None:
    started = start(make_shop(many_lines(5)))  # 5 lines: groups of 3 and 2, B = 2 + 5 + 1 = 8
    views = []
    for _ in range(8):
        views.append(json_body(next_beat(started)))
        put_frames(started, views[-1]["index"], 1)
        complete(started, views[-1]["index"], 1)
    assert [view["role"] for view in views] == ["overview", "closeup", "closeup", "closeup", "overview"] + [
        "closeup",
        "closeup",
        "rotate",
    ]
    assert [len(view["item_labels"]) for view in views] == [3, 1, 1, 1, 2, 1, 1, 1]
    assert views[0]["item_labels"] == ["Món 1", "Món 2", "Món 3"]


def test_beat_labels_are_the_bare_product_names_and_a_quantity_adds_no_beat() -> None:
    shop = make_shop(["Cốc sứ trắng", "Đĩa sứ"], quantities=[3, 2])
    started = start(shop)
    overview = json_body(next_beat(started))
    assert overview["item_labels"] == ["Cốc sứ trắng", "Đĩa sứ"]
    assert overview["product_names"] == ["Cốc sứ trắng", "Đĩa sứ"]
    put_frames(started, 1, 1)
    complete(started, 1, 1)
    first = json_body(next_beat(started))
    put_frames(started, 2, 1)
    complete(started, 2, 1)
    second = json_body(next_beat(started))
    assert first["item_labels"] == ["Cốc sứ trắng"]
    assert second["item_labels"] == ["Đĩa sứ"]
    assert "Đĩa sứ" in second["instruction_vi"]
    assert "(món" not in json.dumps([overview, first, second], ensure_ascii=False)


def test_the_rotate_unit_is_not_revealed_before_its_beat(fake_ai: FakeAiClient) -> None:
    fake_ai.rotate_item_id = "i3"
    started = start(make_shop(many_lines(4)))
    seen: list[str] = []
    for expected in range(1, 7):
        for response in (get_session(started), upload_urls(started, 6)):
            seen.append(response["body"])
        shown = next_beat(started)
        view = json_body(shown)
        assert view["index"] == expected
        if expected < 6:
            seen.append(shown["body"])
            assert view["role"] != "rotate"
        put_frames(started, expected, 1)
        done = complete(started, expected, 1)
        if expected < 6:
            seen.append(done["body"])
        seen.append(get_session(started)["body"])
    for body in seen[:-1]:
        # Nothing before the last beat names it: no rotate role, no rotate template, no "turn the item" sentence.
        assert "rotate" not in body and "Xoay" not in body
    assert view["role"] == "rotate" and view["item_labels"] == ["Món 3"]


def test_the_beat_request_is_the_only_place_the_challenge_is_read(four_lines: Started) -> None:
    """No response of the session carries the challenge itself (templates, variants, other units)."""
    texts = [get_session(four_lines)["body"], next_beat(four_lines)["body"], upload_urls(four_lines, 1)["body"]]
    for text in texts:
        assert "variants" not in text and "catalog_version" not in text and "params" not in text


def test_the_extra_beat_values_of_p1_are_never_sent(four_lines: Started) -> None:
    bodies = []
    while True:
        response = play(four_lines)
        bodies.append(response["body"])
        bodies.append(get_session(four_lines)["body"])
        if json_body(response)["next"] == "done":
            break
    joined = " ".join(bodies)
    for word in ("extra", "assessing", "extra_pending", "awaiting_extra"):
        assert f'"{word}"' not in joined
    assert json_body(get_session(four_lines))["status"] == "complete"


# ------------------------------------------------------------------------------------ upload URLs


def test_upload_urls_expire_5_seconds_after_the_deadline(one_line: Started, fake_clock: FakeClock) -> None:
    view = json_body(next_beat(one_line))
    fake_clock.advance(2)
    response = upload_urls(one_line, 1)
    assert response["statusCode"] == 200
    body = json_body(response)
    assert_matches_schema("beat_upload_urls", body)
    assert body["index"] == 1 and body["attempt"] == 1 and body["content_type"] == "image/jpeg"
    assert body["expires_at"].startswith("2026-11-29T08:00:25")  # 08:00:00 + 20 + 5
    assert view["deadline_at"].startswith("2026-11-29T08:00:20")
    assert [frame["frame_index"] for frame in body["frames"]] == [0, 1, 2]
    for frame in body["frames"]:
        url = urlparse(frame["upload_url"])
        assert url.path.startswith(f"/frames/{one_line.shop.shop_id}/{one_line.request_id}/b1-a1-f")
        query = parse_qs(url.query)
        assert query["X-Amz-Expires"] == ["23"]  # 25 s from the issue, 2 s later
        assert "content-type" in query["X-Amz-SignedHeaders"][0]


def test_upload_urls_stop_5_seconds_after_the_deadline(one_line: Started, fake_clock: FakeClock) -> None:
    next_beat(one_line)
    fake_clock.advance(25)
    assert upload_urls(one_line, 1)["statusCode"] == 200  # exactly the deadline plus 5 s
    fake_clock.advance(0.5)
    response = upload_urls(one_line, 1)
    assert response["statusCode"] == 410 and error_code(response) == "beat_closed"


def test_upload_urls_of_a_beat_not_shown_yet_are_refused(four_lines: Started) -> None:
    response = upload_urls(four_lines, 1)  # nothing was shown yet
    assert response["statusCode"] == 409 and error_code(response) == "beat_not_ready"
    next_beat(four_lines)
    for index in (2, 6):
        response = upload_urls(four_lines, index)
        assert response["statusCode"] == 409 and error_code(response) == "beat_not_ready"


def test_upload_urls_of_a_finished_beat_are_closed(four_lines: Started) -> None:
    play(four_lines)
    response = upload_urls(four_lines, 1)
    assert response["statusCode"] == 410 and error_code(response) == "beat_closed"


@pytest.mark.parametrize("index", ["0", "26", "7", "abc", "-1", "1.5"])
def test_a_beat_index_that_does_not_exist_is_a_404(four_lines: Started, index: str) -> None:
    response = buyer_call("POST", f"/api/buyer/session/beats/{index}/upload-urls", cookie=four_lines.cookie)
    assert response["statusCode"] == 404


def test_the_retake_gets_urls_for_attempt_2(one_line: Started, fake_ai: FakeAiClient) -> None:
    fake_ai.beat_outcomes.append(BeatCheckOutcome.fail)
    play(one_line)
    assert upload_urls(one_line, 1)["statusCode"] == 409  # the retake is not shown yet
    next_beat(one_line)
    body = json_body(upload_urls(one_line, 1))
    assert body["attempt"] == 2 and "b1-a2-f0.jpg" in body["frames"][0]["upload_url"]


# -------------------------------------------------------------------------------- completing a beat


def test_a_passing_beat_moves_on(one_line: Started, fake_ai: FakeAiClient) -> None:
    next_beat(one_line)
    put_frames(one_line, 1, 1)
    response = complete(one_line, 1, 1)
    assert response["statusCode"] == 200
    body = json_body(response)
    assert_matches_schema("beat_complete_result", body)
    assert body == {
        "index": 1,
        "attempt": 1,
        "outcome": "pass",
        "hint_vi": None,
        "next": "next_beat",
        "attempts_left": 1,
    }
    assert fake_ai.calls["check_beat"] == 1
    assert json_body(get_session(one_line))["beats"][0]["status"] == "passed"


def test_check_beat_gets_the_frames_the_items_and_the_beat_of_the_attempt(
    four_lines: Started, fake_ai: FakeAiClient
) -> None:
    for _ in range(3):
        play(four_lines)
    overview, first_closeup, second_closeup = (call.input for call in fake_ai.requests["check_beat"])
    shop_id, request_id = four_lines.shop.shop_id, four_lines.request_id
    assert overview.frame_keys == [f"frames/{shop_id}/{request_id}/b1-a1-f{n}.jpg" for n in range(3)]
    assert overview.role.value == "overview" and overview.beat_index == 1 and overview.attempt == 1
    assert [item.item_id for item in overview.items] == ["i1", "i2", "i3", "i4"]
    assert overview.compare_frame_key is None
    assert [item.item_id for item in first_closeup.items] == ["i1"] and first_closeup.items[0].item_label == "Món 1"
    # The closeup is compared with the best frame (index 2 in the fake's answer) of the overview of its group.
    assert first_closeup.compare_frame_key == f"frames/{shop_id}/{request_id}/b1-a1-f2.jpg"
    assert second_closeup.compare_frame_key == f"frames/{shop_id}/{request_id}/b1-a1-f2.jpg"
    assert first_closeup.params.point_from is not None and first_closeup.template_id == "closeup_point"


def test_the_rotate_beat_is_compared_with_the_closeup_of_its_item(fake_ai: FakeAiClient) -> None:
    fake_ai.rotate_item_id = "i2"
    started = start(make_shop(many_lines(2)))
    play_all(started)
    rotate = fake_ai.requests["check_beat"][-1].input
    assert rotate.role.value == "rotate" and [item.item_id for item in rotate.items] == ["i2"]
    closeup_of_i2 = fake_ai.requests["check_beat"][2].input
    assert closeup_of_i2.items[0].item_id == "i2"
    expected = f"frames/{started.shop.shop_id}/{started.request_id}/b{closeup_of_i2.beat_index}-a1-f2.jpg"
    assert rotate.compare_frame_key == expected


def test_a_failed_try_asks_for_a_retake_with_the_second_variant(one_line: Started, fake_ai: FakeAiClient) -> None:
    fake_ai.beat_outcomes.append(BeatCheckOutcome.fail)
    first = json_body(next_beat(one_line))
    put_frames(one_line, 1, 1)
    body = json_body(complete(one_line, 1, 1))
    assert body["outcome"] == "fail" and body["next"] == "retry" and body["attempts_left"] == 1
    assert body["hint_vi"]
    retake = json_body(next_beat(one_line))
    assert retake["index"] == 1 and retake["attempt"] == 2
    assert retake["instruction_vi"] != first["instruction_vi"]  # variant 2 has its own parameters
    row = session_row(one_line)
    assert [attempt["attempt"] for attempt in row["beats"][0]["attempts"]] == [1, 2]
    assert row["beats"][0]["attempts"][0]["params"]["fingers"] == 2
    assert row["beats"][0]["attempts"][1]["params"]["fingers"] == 4


def test_an_unclear_check_counts_as_a_try(one_line: Started, fake_ai: FakeAiClient) -> None:
    fake_ai.beat_outcomes.append(BeatCheckOutcome.unclear)
    next_beat(one_line)
    put_frames(one_line, 1, 1)
    body = json_body(complete(one_line, 1, 1))
    assert body["outcome"] == "unclear" and body["next"] == "retry" and body["hint_vi"]
    assert json_body(next_beat(one_line))["attempt"] == 2


def test_two_failed_tries_fail_the_beat_and_the_session_goes_on(four_lines: Started, fake_ai: FakeAiClient) -> None:
    fake_ai.beat_outcomes.extend([BeatCheckOutcome.fail, BeatCheckOutcome.fail])
    play(four_lines)
    second = json_body(play(four_lines))
    assert second["attempt"] == 2 and second["outcome"] == "fail"
    assert second["next"] == "next_beat" and second["attempts_left"] == 0
    statuses = [beat["status"] for beat in json_body(get_session(four_lines))["beats"]]
    assert statuses == ["failed", "pending", "pending", "pending", "pending", "pending"]
    assert json_body(next_beat(four_lines))["index"] == 2


def test_missing_frames_are_a_422_and_do_not_count(one_line: Started, fake_ai: FakeAiClient) -> None:
    next_beat(one_line)
    put_frames(one_line, 1, 1, frames=(0, 1))
    response = complete(one_line, 1, 1)
    assert response["statusCode"] == 422 and error_code(response) == "frames_missing"
    assert fake_ai.calls["check_beat"] == 0
    put_frames(one_line, 1, 1, frames=(2,))
    assert complete(one_line, 1, 1)["statusCode"] == 200  # same attempt, now with all three


def test_a_frame_over_1_5_mb_is_a_413(one_line: Started, fake_ai: FakeAiClient) -> None:
    next_beat(one_line)
    put_frames(one_line, 1, 1, frames=(0, 1), size=1_572_864)  # exactly 1.5 MB is allowed
    put_frames(one_line, 1, 1, frames=(2,), size=1_572_865)
    response = complete(one_line, 1, 1)
    assert response["statusCode"] == 413 and error_code(response) == "frame_too_large"
    assert fake_ai.calls["check_beat"] == 0
    put_frames(one_line, 1, 1, frames=(2,))
    assert complete(one_line, 1, 1)["statusCode"] == 200


def test_a_frame_that_is_not_a_jpeg_is_refused(one_line: Started, fake_ai: FakeAiClient) -> None:
    next_beat(one_line)
    put_frames(one_line, 1, 1, content_type="image/png")
    response = complete(one_line, 1, 1)
    assert response["statusCode"] == 422 and error_code(response) == "frames_missing"
    assert fake_ai.calls["check_beat"] == 0


def test_done_with_the_wrong_attempt_number_or_beat_is_invalid_state(one_line: Started) -> None:
    assert error_code(complete(one_line, 1, 1)) == "invalid_state"  # nothing is running
    next_beat(one_line)
    put_frames(one_line, 1, 1)
    assert error_code(complete(one_line, 1, 2)) == "invalid_state"
    assert error_code(complete(one_line, 2, 1)) == "invalid_state"
    assert complete(one_line, 1, 1)["statusCode"] == 200
    assert error_code(complete(one_line, 1, 1)) == "invalid_state"  # a second "done" for the same attempt


def test_a_body_without_capture_meta_is_a_400(one_line: Started) -> None:
    next_beat(one_line)
    response = buyer_call("POST", "/api/buyer/session/beats/1/complete", body={"attempt": 1}, cookie=one_line.cookie)
    assert response["statusCode"] == 400


def test_the_capture_meta_is_kept_with_the_attempt(one_line: Started) -> None:
    play(one_line)
    attempt = session_row(one_line)["beats"][0]["attempts"][0]
    assert attempt["capture_meta"]["camera_label"] == CAPTURE_META["camera_label"]
    assert attempt["check"]["outcome"] == "pass" and attempt["best_frame_index"] == 2
    assert attempt["outcome"] == "pass" and len(attempt["frame_keys"]) == 3
    assert attempt["issued_at"].startswith("2026-11-29T08:00:00") and attempt["completed_at"]


def test_every_write_of_the_session_raises_rev(one_line: Started) -> None:
    assert session_row(one_line)["rev"] == 0
    next_beat(one_line)  # 1
    put_frames(one_line, 1, 1)
    complete(one_line, 1, 1)  # 2
    assert session_row(one_line)["rev"] == 2


def test_a_write_with_a_stale_rev_loses(one_line: Started, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two calls at once read rev N; only the first write (rev = N) lands, the other is a 409."""
    from app import capture_session

    next_beat(one_line)
    put_frames(one_line, 1, 1)
    original = capture_session._run_check

    def check_then_rival(*args: Any, **kwargs: Any) -> Any:
        answer = original(*args, **kwargs)
        db.table("capture_sessions").update_item(
            Key={"request_id": one_line.request_id},
            UpdateExpression="SET rev = rev + :one",
            ExpressionAttributeValues={":one": 1},
        )
        return answer

    monkeypatch.setattr(capture_session, "_run_check", check_then_rival)
    response = complete(one_line, 1, 1)
    assert response["statusCode"] == 409 and error_code(response) == "invalid_state"


# ------------------------------------------------------------------------------------------- lateness


def test_done_after_the_deadline_plus_5_seconds_is_late_and_calls_no_model(
    one_line: Started, fake_clock: FakeClock, fake_ai: FakeAiClient
) -> None:
    next_beat(one_line)
    put_frames(one_line, 1, 1)
    fake_clock.advance(25.5)
    response = complete(one_line, 1, 1)
    assert response["statusCode"] == 200
    body = json_body(response)
    assert body["outcome"] == "late" and body["next"] == "retry" and body["attempts_left"] == 1 and body["hint_vi"]
    assert fake_ai.calls["check_beat"] == 0
    assert session_row(one_line)["beats"][0]["attempts"][0]["outcome"] == "late"
    retake = json_body(next_beat(one_line))
    assert retake["attempt"] == 2 and retake["issued_at"].startswith("2026-11-29T08:00:25")


def test_done_inside_the_5_second_grace_is_checked(
    one_line: Started, fake_clock: FakeClock, fake_ai: FakeAiClient
) -> None:
    next_beat(one_line)
    put_frames(one_line, 1, 1)
    fake_clock.advance(25)
    assert json_body(complete(one_line, 1, 1))["outcome"] == "pass"
    assert fake_ai.calls["check_beat"] == 1


def test_two_late_tries_fail_the_beat(four_lines: Started, fake_clock: FakeClock) -> None:
    for _ in range(2):
        next_beat(four_lines)
        fake_clock.advance(26)
        body = json_body(complete(four_lines, 1, json_body(get_session(four_lines))["current_beat"]["attempt"]))
    assert body["outcome"] == "late" and body["next"] == "next_beat" and body["attempts_left"] == 0
    assert json_body(get_session(four_lines))["beats"][0]["status"] == "failed"


def test_an_abandoned_beat_is_recorded_late_by_the_next_call(
    four_lines: Started, fake_clock: FakeClock, fake_ai: FakeAiClient
) -> None:
    next_beat(four_lines)
    fake_clock.advance(26)
    retake = json_body(next_beat(four_lines))
    assert retake["index"] == 1 and retake["attempt"] == 2
    attempts = session_row(four_lines)["beats"][0]["attempts"]
    assert [attempt["outcome"] for attempt in attempts] == ["late", None]
    assert fake_ai.calls["check_beat"] == 0
    fake_clock.advance(26)
    after_second = json_body(next_beat(four_lines))
    assert after_second["index"] == 2 and after_second["attempt"] == 1  # beat 1 failed after 2 late tries
    assert json_body(get_session(four_lines))["beats"][0]["status"] == "failed"


def test_abandoning_the_last_try_of_the_last_beat_finishes_the_session(
    one_line: Started, fake_clock: FakeClock, trigger: RecordingPipelineTrigger
) -> None:
    for _ in range(2):  # beats 1 and 2 pass
        play(one_line)
    next_beat(one_line)  # beat 3, the rotate beat
    fake_clock.advance(26)
    next_beat(one_line)  # recorded late, retake of beat 3
    fake_clock.advance(26)
    response = next_beat(one_line)  # recorded late again: the session is over
    assert response["statusCode"] == 409 and error_code(response) == "session_complete"
    assert request_row(one_line)["status"] == "assessing"
    assert trigger.invocations == [{"shop_id": one_line.shop.shop_id, "request_id": one_line.request_id}]


# ----------------------------------------------------------------------------- the AI function fails


def test_a_check_beat_error_is_unclear_busy_and_not_a_try(
    one_line: Started, fake_ai: FakeAiClient, fake_clock: FakeClock
) -> None:
    fake_ai.fail_next("check_beat", AI_DOWN)
    first = json_body(next_beat(one_line))
    put_frames(one_line, 1, 1)
    response = complete(one_line, 1, 1)
    assert response["statusCode"] == 200
    body = json_body(response)
    assert_matches_schema("beat_complete_result", body)
    assert body["outcome"] == "unclear" and body["hint_vi"] and body["next"] == "retry" and body["attempts_left"] == 1
    assert session_row(one_line)["beats"][0]["attempts"] == []  # nothing counted

    fake_clock.advance(7)
    replay = json_body(next_beat(one_line))
    assert replay["index"] == 1 and replay["attempt"] == 1  # the same attempt, with a new clock
    assert replay["instruction_vi"] == first["instruction_vi"]
    assert replay["issued_at"] > first["issued_at"] and replay["deadline_at"] > first["deadline_at"]

    put_frames(one_line, 1, 1)
    assert json_body(complete(one_line, 1, 1))["outcome"] == "pass"
    assert fake_ai.calls["check_beat"] == 2


def test_an_error_on_the_retake_replays_the_retake(one_line: Started, fake_ai: FakeAiClient) -> None:
    fake_ai.beat_outcomes.append(BeatCheckOutcome.fail)
    play(one_line)
    fake_ai.fail_next("check_beat", AI_DOWN)
    next_beat(one_line)
    put_frames(one_line, 1, 2)
    body = json_body(complete(one_line, 1, 2))
    assert body["outcome"] == "unclear" and body["next"] == "retry" and body["attempt"] == 2
    replay = json_body(next_beat(one_line))
    assert replay["attempt"] == 2
    assert len(session_row(one_line)["beats"][0]["attempts"]) == 2


def test_an_error_response_of_the_ai_function_counts_its_cost_and_is_not_a_try(
    one_line: Started, fake_ai: FakeAiClient
) -> None:
    failure = AiErrorResponse.model_validate(
        {
            "schema_version": "1.0",
            "error": {
                "code": "llm_timeout",
                "message": "timeout",
                "llm_usage": [
                    {
                        "task": "check_beat",
                        "tier": "fast",
                        "provider": "anthropic",
                        "model": "claude-haiku-5-5",
                        "attempt": 1,
                        "input_tokens": 100,
                        "output_tokens": 0,
                        "latency_ms": 9000,
                        "cost_usd_micros": 150,
                        "ok": False,
                        "error_code": "llm_timeout",
                    }
                ],
            },
        }
    )
    fake_ai.fail_next("check_beat", failure)
    before = cost.today_micros()
    next_beat(one_line)
    put_frames(one_line, 1, 1)
    body = json_body(complete(one_line, 1, 1))
    assert body["outcome"] == "unclear" and body["next"] == "retry"
    assert cost.today_micros() - before == 150
    assert session_row(one_line)["beats"][0]["attempts"] == []


# --------------------------------------------------------------------------------- the last beat


def test_the_last_beat_hands_the_request_to_the_pipeline(
    one_line: Started, trigger: RecordingPipelineTrigger, fake_ai: FakeAiClient
) -> None:
    results = play_all(one_line)
    assert [result["next"] for result in results] == ["next_beat", "next_beat", "done"]
    assert request_row(one_line)["status"] == "assessing"
    assert session_row(one_line)["status"] == "complete"
    assert trigger.invocations == [{"shop_id": one_line.shop.shop_id, "request_id": one_line.request_id}]
    assert json_body(get_session(one_line))["status"] == "complete"
    assert json_body(get_session(one_line))["current_beat"] is None
    assert fake_ai.calls["assess"] == 0  # the pipeline does that, not this request
    assert fake_ai.calls["check_beat"] == 3


def test_the_request_keeps_the_capture_for_the_pipeline(one_line: Started) -> None:
    play_all(one_line)
    request = request_row(one_line)
    capture = request["capture"]
    assert [beat["index"] for beat in capture] == [1, 2, 3]
    assert [beat["role"] for beat in capture] == ["overview", "closeup", "rotate"]
    assert [beat["status"] for beat in capture] == ["passed"] * 3
    assert all(beat["item_ids"] == ["i1"] for beat in capture)
    first = capture[0]["attempts"][0]
    assert set(first) == {"attempt", "instruction_vi", "outcome", "hint_vi", "frames", "issued_at", "completed_at"}
    assert [frame["frame_index"] for frame in first["frames"]] == [0, 1, 2]
    assert first["frames"][0]["s3_key"].endswith("b1-a1-f0.jpg") and first["outcome"] == "pass"
    # what only the pipeline needs stays in the session row
    kept = session_row(one_line)["beats"][0]["attempts"][0]
    assert kept["frame_keys"][0].endswith("b1-a1-f0.jpg") and kept["check"]["outcome"] == "pass"
    assert request["items"][0]["verdict"] is None  # the pipeline writes the verdict
    assert request["updated_at"].startswith("2026-11-29T08:00:00")


def _as_urls(capture: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """`requests.capture` with every `s3_key` swapped for a URL, the way `app.inbox` serves it."""
    beats: list[dict[str, Any]] = json.loads(json.dumps(capture, default=str))
    for beat in beats:
        for attempt in beat["attempts"]:
            attempt["frames"] = [
                {"frame_index": frame["frame_index"], "url": f"https://media.example.com/{frame['s3_key']}"}
                for frame in attempt["frames"]
            ]
    return beats


def test_the_stored_capture_has_the_shape_of_capture_beat_view(fake_ai: FakeAiClient) -> None:
    started = start(make_shop(many_lines(1), order_code="DH-SHAPE1"))
    fake_ai.beat_outcomes.append(BeatCheckOutcome.fail)  # beat 1: a failed try, then a passing retake
    play_all(started)
    capture = request_row(started)["capture"]
    for beat in _as_urls(capture):
        CaptureBeatView.model_validate(beat)
        assert_matches_schema("capture_beat_view", beat)
        for attempt in beat["attempts"]:
            assert [frame["frame_index"] for frame in attempt["frames"]] == [0, 1, 2]
    assert [attempt["attempt"] for attempt in capture[0]["attempts"]] == [1, 2]
    assert [attempt["outcome"] for attempt in capture[0]["attempts"]] == ["fail", "pass"]


@AWAITS_C3C
def test_the_conclusion_page_reads_a_request_that_was_just_captured(one_line: Started) -> None:
    play_all(one_line)
    detail = inbox.detail(one_line.shop.shop_id, one_line.request_id)
    assert_matches_schema("request_detail", json.loads(detail.model_dump_json()))
    assert [beat.index for beat in detail.capture] == [1, 2, 3]
    assert all(len(attempt.frames) == 3 for beat in detail.capture for attempt in beat.attempts)


def test_after_the_end_the_buyer_cannot_go_on(one_line: Started, trigger: RecordingPipelineTrigger) -> None:
    play_all(one_line)
    response = next_beat(one_line)
    assert response["statusCode"] == 409 and error_code(response) == "session_complete"
    assert error_code(upload_urls(one_line, 3)) == "beat_closed"
    assert error_code(complete(one_line, 3, 1)) == "invalid_state"
    assert len(trigger.invocations) == 1  # the pipeline starts once


def test_a_request_the_seller_reopened_cannot_be_finished(one_line: Started, trigger: RecordingPipelineTrigger) -> None:
    for _ in range(2):
        play(one_line)
    db.table("requests").update_item(
        Key={"shop_id": one_line.shop.shop_id, "request_id": one_line.request_id},
        UpdateExpression="SET #s = :s",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":s": "reopened"},
    )
    response = next_beat(one_line)  # (24) after the reopen
    assert response["statusCode"] == 410 and error_code(response) == "session_expired"
    assert trigger.invocations == [] and request_row(one_line)["status"] == "reopened"
    assert session_row(one_line)["status"] == "expired"
    assert [beat["status"] for beat in request_row(one_line)["capture"]][:2] == ["passed", "passed"]  # kept


@AWAITS_C3C
def test_the_summary_is_written_after_every_attempt_while_capturing(one_line: Started) -> None:
    play(one_line)  # beat 1 passes
    request = request_row(one_line)
    assert request["status"] == "capturing"
    assert request["capture"][0]["attempts"][0]["frames"] == [
        {"frame_index": 0, "s3_key": frame_key(one_line.shop.shop_id, one_line.request_id, 1, 1, 0)},
        {"frame_index": 1, "s3_key": frame_key(one_line.shop.shop_id, one_line.request_id, 1, 1, 1)},
        {"frame_index": 2, "s3_key": frame_key(one_line.shop.shop_id, one_line.request_id, 1, 1, 2)},
    ]
    detail = inbox.detail(one_line.shop.shop_id, one_line.request_id)
    assert_matches_schema("request_detail", json.loads(detail.model_dump_json()))
    assert [beat.index for beat in detail.capture][:1] == [1] and len(detail.capture[0].attempts[0].frames) == 3


def test_a_late_attempt_is_in_the_summary_with_no_frames(one_line: Started, fake_clock: FakeClock) -> None:
    next_beat(one_line)
    fake_clock.advance(26)
    next_beat(one_line)  # records attempt 1 as late, shows the retake
    request = request_row(one_line)
    assert request["status"] == "capturing"
    attempts = request["capture"][0]["attempts"]
    assert attempts[0]["outcome"] == "late" and attempts[0]["frames"] == []
    assert attempts[1]["outcome"] is None


def test_every_endpoint_of_the_session_says_expired_once_the_request_is_reopened(one_line: Started) -> None:
    next_beat(one_line)
    db.table("requests").update_item(
        Key={"shop_id": one_line.shop.shop_id, "request_id": one_line.request_id},
        UpdateExpression="SET #s = :s",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":s": "reopened"},
    )
    for response in (get_session(one_line), next_beat(one_line), upload_urls(one_line, 1), complete(one_line, 1, 1)):
        assert response["statusCode"] == 410 and error_code(response) == "session_expired"
    assert session_row(one_line)["status"] == "expired"


def test_a_failed_start_of_the_pipeline_does_not_fail_the_buyer(
    one_line: Started, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from app import capture_session

    class Broken:
        def start(self, shop_id: str, request_id: str) -> None:
            raise RuntimeError(f"secret {shop_id}")

    monkeypatch.setattr(capture_session, "get_pipeline_trigger", lambda *_: Broken())
    results = play_all(one_line)
    assert results[-1]["next"] == "done"
    assert request_row(one_line)["status"] == "needs_human"  # not stuck in `assessing`
    assert session_row(one_line)["status"] == "complete"
    assert audit_actions(one_line.request_id)[-1] == "assessment_failed"
    assert "pipeline_start_failed" in caplog.text and "secret" not in caplog.text


def test_a_config_error_when_starting_the_pipeline_also_ends_in_needs_human(
    one_line: Started, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import capture_session
    from app.config import ConfigError

    def broken(*_: Any) -> None:
        raise ConfigError("PIPELINE_FUNCTION_NAME is not set")

    monkeypatch.setattr(capture_session, "get_pipeline_trigger", broken)
    assert play_all(one_line)[-1]["next"] == "done"
    assert request_row(one_line)["status"] == "needs_human"


def test_a_failed_start_does_not_overwrite_a_request_that_already_moved_on(
    one_line: Started, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import capture_session

    class MovesThenBreaks:
        def start(self, shop_id: str, request_id: str) -> None:
            db.table("requests").update_item(
                Key={"shop_id": shop_id, "request_id": request_id},
                UpdateExpression="SET #s = :s",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":s": "ready"},
            )
            raise RuntimeError("late")

    monkeypatch.setattr(capture_session, "get_pipeline_trigger", lambda *_: MovesThenBreaks())
    play_all(one_line)
    assert request_row(one_line)["status"] == "ready"


# ----------------------------------------------------------------------- attempts left, capture_started


def test_attempts_left_stays_when_the_second_try_is_not_counted(one_line: Started, fake_ai: FakeAiClient) -> None:
    fake_ai.beat_outcomes.append(BeatCheckOutcome.fail)
    first = json_body(play(one_line))
    assert first["next"] == "retry" and first["attempts_left"] == 1
    fake_ai.fail_next("check_beat", AI_DOWN)
    next_beat(one_line)
    put_frames(one_line, 1, 2)
    body = json_body(complete(one_line, 1, 2))
    assert body["next"] == "retry" and body["attempts_left"] == 1  # never 0 together with a retry
    final = json_body(play(one_line))  # the replayed second try
    assert final["attempt"] == 2 and final["attempts_left"] == 0 and final["next"] != "retry"


def test_capture_started_is_logged_once_when_the_first_check_fails(one_line: Started, fake_ai: FakeAiClient) -> None:
    fake_ai.fail_next("check_beat", AI_DOWN)
    next_beat(one_line)
    put_frames(one_line, 1, 1)
    complete(one_line, 1, 1)
    next_beat(one_line)  # shows the same attempt again
    assert audit_actions(one_line.request_id).count("capture_started") == 1
    play_all(one_line)
    assert audit_actions(one_line.request_id).count("capture_started") == 1


def test_a_capture_that_ran_out_keeps_the_beats_taken_so_far(four_lines: Started, fake_clock: FakeClock) -> None:
    play(four_lines)
    next_beat(four_lines)
    fake_clock.advance(30 * 60 + 1)
    assert error_code(get_session(four_lines)) == "session_expired"
    request = request_row(four_lines)
    assert request["status"] == "capture_expired"
    assert [beat["status"] for beat in request["capture"]][:2] == ["passed", "issued"]
    assert len(request["capture"][0]["attempts"][0]["frames"]) == 3
    assert (
        request["capture"][1]["attempts"][0]["frames"] == [] and request["capture"][1]["attempts"][0]["outcome"] is None
    )
    for beat in _as_urls(request["capture"]):
        CaptureBeatView.model_validate(beat)


# --------------------------------------------------------------------------------- cost and audit


def test_the_cost_of_every_check_is_in_the_daily_counter(one_line: Started, fake_ai: FakeAiClient) -> None:
    fake_ai.cost_micros["classify"] = 100
    fake_ai.cost_micros["check_beat"] = 7
    started = start(make_shop(many_lines(1), order_code="DH-COST01"))
    after_classify = cost.today_micros()
    play_all(started)
    counter = db.get_item("counters", {"counter_key": cost.counter_key()})
    assert counter is not None
    assert cost.today_micros() - after_classify == 3 * 7  # three beats, one check each
    assert counter["llm_calls"] >= 4


def test_the_audit_log_follows_the_capture(one_line: Started) -> None:
    play_all(one_line)
    assert audit_actions(one_line.request_id) == [
        "request_created",
        "request_classified",
        "capture_started",
        "beat_completed",
        "beat_completed",
        "beat_completed",
        "capture_completed",
    ]
    text = json.dumps(db.table("audit_log").scan()["Items"], default=str, ensure_ascii=False)
    assert "Trần Văn Minh" not in text and "minh.tran" not in text


def test_the_lines_stay_locked_after_the_capture(one_line: Started) -> None:
    play_all(one_line)
    assert order_row(one_line.shop)["active_requests"] == {"i1": one_line.request_id}
    assert submit(one_line.shop, ["i1"])["statusCode"] == 409
