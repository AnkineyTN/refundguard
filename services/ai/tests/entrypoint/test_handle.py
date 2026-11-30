"""``handle``: the three modes, bad payloads, model errors and unexpected errors (docs/contracts/ai.md section 2)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from app import entrypoint
from app.llm.fake import FakeBadJSON, FakeJSON, FakeLLMClient, fake_runner
from app.runtime import LazyRuntime, start
from app.schemas.generated import AiErrorResponse
from tests.classify.helpers import model_answer
from tests.entrypoint.helpers import (
    SECRET_COMPLAINT,
    SECRET_KEY,
    SECRET_PRODUCT,
    assess_request,
    assess_runner,
    check_beat_request,
    check_beat_runner,
    classify_request,
    classify_runner,
    contract_def_errors,
    example,
    frames,
    rate_limited_runner,
    timeout_runner,
)


def assert_error(response: dict[str, Any], code: str) -> dict[str, Any]:
    assert contract_def_errors("ai_error_response", response) == []
    AiErrorResponse.model_validate(response)
    assert response["schema_version"] == "1.0"
    assert response["error"]["code"] == code
    return response["error"]


def test_classify_example_gives_a_valid_classify_result() -> None:
    response = entrypoint.handle(classify_request(), runner=classify_runner(), frames=frames())

    assert contract_def_errors("classify_result", response) == []
    assert response["classification"]["source"] == "model"
    assert response["challenge"] is not None


def test_the_single_item_classify_example_gives_a_valid_classify_result() -> None:
    request = example("ai_request.classify")
    runner = fake_runner(FakeLLMClient(script={"classify": [FakeJSON(model_answer(1))]}))

    response = entrypoint.handle(request, runner=runner, frames=frames())

    assert contract_def_errors("classify_result", response) == []
    assert response["classification"]["source"] == "model"


def test_check_beat_example_gives_a_valid_beat_check_result() -> None:
    response = entrypoint.handle(check_beat_request(), runner=check_beat_runner(), frames=frames())

    assert contract_def_errors("beat_check_result", response) == []
    assert len(response["llm_usage"]) == 1


def test_assess_example_gives_a_valid_verdict() -> None:
    response = entrypoint.handle(assess_request(), runner=assess_runner(), frames=frames())

    assert contract_def_errors("verdict", response) == []
    assert response["item_id"] == "i1"


def test_the_error_example_of_the_contract_is_what_an_error_response_looks_like() -> None:
    error = entrypoint.error_response(entrypoint.AiErrorCode.llm_timeout, "assess: the model timed out")
    assert contract_def_errors("ai_error_response", error) == []


@pytest.mark.parametrize("payload", [None, [], "classify", 5, [{"mode": "classify"}]])
def test_a_payload_that_is_not_an_object_is_bad_input(payload: Any) -> None:
    response = entrypoint.handle(payload, runner=classify_runner(), frames=frames())

    assert assert_error(response, "bad_input")["llm_usage"] == []


@pytest.mark.parametrize("mode", ["delete", "", None, 3, ["classify"], {"a": 1}])
def test_an_unknown_mode_is_bad_input(mode: Any) -> None:
    request = classify_request() | {"mode": mode}

    assert_error(entrypoint.handle(request, runner=classify_runner(), frames=frames()), "bad_input")


def test_a_missing_mode_is_bad_input() -> None:
    request = classify_request()
    del request["mode"]

    assert_error(entrypoint.handle(request, runner=classify_runner(), frames=frames()), "bad_input")


@pytest.mark.parametrize("version", ["2.0", "", None, 1])
def test_a_wrong_schema_version_is_bad_input_and_the_model_is_not_called(version: Any) -> None:
    client = FakeLLMClient(script={"classify": []})
    request = classify_request() | {"schema_version": version}

    response = entrypoint.handle(request, runner=fake_runner(client), frames=frames())

    error = assert_error(response, "bad_input")
    assert "schema_version" in error["message"]
    assert client.calls == []


def test_an_input_that_breaks_the_schema_is_bad_input_and_names_only_the_field() -> None:
    request = classify_request()
    request["input"]["items"][0]["item_id"] = "not-an-item-id"
    request["input"]["items"][0]["complaint_text"] = SECRET_COMPLAINT
    request["input"]["items"][1]["product_name"] = SECRET_PRODUCT
    request["input"]["items"][1]["item_label"] = SECRET_PRODUCT
    request["input"]["items"][2][SECRET_KEY] = SECRET_COMPLAINT

    response = entrypoint.handle(request, runner=classify_runner(), frames=frames())

    error = assert_error(response, "bad_input")
    assert "input.items.0.item_id" in error["message"]
    text = json.dumps(response, ensure_ascii=False)
    for secret in (SECRET_COMPLAINT, SECRET_PRODUCT, SECRET_KEY, "not-an-item-id"):
        assert secret not in text


def test_a_message_never_holds_text_of_the_example_payload() -> None:
    request = assess_request()
    request["input"]["group"] = "not_a_group"
    text = json.dumps(entrypoint.handle(request, runner=assess_runner(), frames=frames()), ensure_ascii=False)

    for fragment in (request["input"]["complaint_text"], request["input"]["product_name"], "frames/", "references/"):
        assert fragment not in text


def test_a_challenge_error_in_classify_is_bad_input() -> None:
    request = classify_request()
    request["input"]["items"][1]["item_id"] = "i1"  # the same item twice: found before the model is paid for

    response = entrypoint.handle(request, runner=classify_runner(), frames=frames())

    assert assert_error(response, "bad_input")["llm_usage"] == []


@pytest.mark.parametrize("make_request", [check_beat_request, assess_request])
def test_a_timeout_in_check_beat_and_assess_keeps_the_code_and_every_usage(make_request: Any) -> None:
    response = entrypoint.handle(make_request(), runner=timeout_runner(), frames=frames())

    error = assert_error(response, "llm_timeout")
    assert len(error["llm_usage"]) == 3  # 1 attempt and 2 retries
    assert all(row["ok"] is False and row["error_code"] == "llm_timeout" for row in error["llm_usage"])


@pytest.mark.parametrize("make_request", [check_beat_request, assess_request])
def test_a_rate_limit_in_check_beat_and_assess_keeps_the_code_and_every_usage(make_request: Any) -> None:
    response = entrypoint.handle(make_request(), runner=rate_limited_runner(), frames=frames())

    error = assert_error(response, "llm_rate_limited")
    assert len(error["llm_usage"]) == 3  # 1 attempt and 2 retries
    assert all(row["ok"] is False and row["error_code"] == "llm_rate_limited" for row in error["llm_usage"])


def test_a_rate_limit_in_classify_is_a_fallback_result_and_not_an_error() -> None:
    response = entrypoint.handle(classify_request(), runner=rate_limited_runner(), frames=frames())

    assert contract_def_errors("classify_result", response) == []
    assert response["classification"]["source"] == "fallback"
    assert response["classification"]["llm_usage"] != []


@pytest.mark.parametrize("make_request", [check_beat_request, assess_request])
def test_a_bad_answer_twice_in_check_beat_and_assess_is_llm_bad_output(make_request: Any) -> None:
    mode = make_request()["mode"]
    client = FakeLLMClient(script={mode: [FakeBadJSON(), FakeBadJSON()]})

    response = entrypoint.handle(make_request(), runner=fake_runner(client), frames=frames())

    error = assert_error(response, "llm_bad_output")
    assert len(error["llm_usage"]) == 2


def test_a_model_error_in_classify_is_a_fallback_result_and_not_an_error() -> None:
    response = entrypoint.handle(classify_request(), runner=timeout_runner(), frames=frames())

    assert contract_def_errors("classify_result", response) == []
    assert response["classification"]["source"] == "fallback"
    assert len(response["classification"]["llm_usage"]) == 3
    assert {item["group"] for item in response["classification"]["items"]} == {"physical_damage"}


class BrokenFrames:
    def read(self, s3_key: str) -> bytes:
        raise OSError(f"cannot open {s3_key}")


def test_a_frame_that_cannot_be_read_is_internal_error_without_the_key() -> None:
    response = entrypoint.handle(check_beat_request(), runner=check_beat_runner(), frames=BrokenFrames())

    assert_error(response, "internal_error")
    assert "frames/" not in json.dumps(response)


@pytest.mark.parametrize(
    ("mode", "function", "make_request"),
    [
        ("classify", "classify", classify_request),
        ("check_beat", "check_beat", check_beat_request),
        ("assess", "assess", assess_request),
    ],
)
def test_an_unexpected_error_is_internal_error_without_traceback_or_payload(
    monkeypatch: pytest.MonkeyPatch, mode: str, function: str, make_request: Any
) -> None:
    def boom(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError(f"bug while reading {SECRET_COMPLAINT}")

    monkeypatch.setattr(entrypoint, function, boom)
    request = make_request()
    assert request["mode"] == mode

    response = entrypoint.handle(request, runner=classify_runner(), frames=frames())

    error = assert_error(response, "internal_error")
    text = json.dumps(response)
    assert "Traceback" not in text and SECRET_COMPLAINT not in text and "RuntimeError" not in text
    assert error["llm_usage"] == []


def test_handle_never_raises_for_a_hostile_payload() -> None:
    class Hostile(dict[str, Any]):
        def get(self, *args: Any, **kwargs: Any) -> Any:
            raise RuntimeError("no")

    response = entrypoint.handle(Hostile(mode="classify"), runner=classify_runner(), frames=frames())

    assert_error(response, "internal_error")


def test_serve_never_raises_when_start_up_failed_and_the_payload_is_hostile(monkeypatch: pytest.MonkeyPatch) -> None:
    class Hostile(dict[str, Any]):
        def get(self, *args: Any, **kwargs: Any) -> Any:
            raise RuntimeError("no")

    monkeypatch.setattr(entrypoint, "RUNTIME", LazyRuntime(lambda: start({})))

    for payload in (Hostile(mode="classify"), "not a mapping", None, 42, ["classify"]):
        assert_error(entrypoint.serve(payload), "internal_error")
