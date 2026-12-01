"""E2: a decision on a request that is `awaiting_extra` (way (c), P1) also makes exactly one decision email."""

from __future__ import annotations

import pytest

from app.ai_client import FakeAiClient
from tests.events import json_body
from tests.extra_beat.helpers import decide, detail, request_row, to_awaiting
from tests.mail_helpers import MailSetup, Outbox

pytestmark = pytest.mark.usefixtures("_moto")


def test_a_decision_while_waiting_for_the_extra_beat_sends_one_email(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, mail_on: MailSetup, outbox: Outbox
) -> None:
    started = to_awaiting(monkeypatch, fake_ai).started
    response = decide(started, "i1", "request_more_evidence")
    assert response["statusCode"] == 200, response["body"]
    body = json_body(response)
    assert body["status"] == "ready"
    assert [record["email_id"] for record in body["emails"]] == [f"{started.request_id}-1"]
    record = body["emails"][0]
    assert record["status"] == "sent" and record["item_ids"] == ["i1"]
    assert "shop cần thêm ảnh" in record["body_text"]
    assert len(outbox.messages) == 1 and len(outbox.connections) == 1
    row = request_row(started)
    assert row["decision_rounds"] == 1 and row["emails"][0]["status"] == "sent"
    assert detail(started)["emails"][0]["status"] == "sent"


def test_the_email_is_saved_in_the_same_write_as_the_decision_when_the_phase_ends(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, mail_on: MailSetup, outbox: Outbox
) -> None:
    """A failed send leaves the decision, the end of the phase and the record all saved."""
    from tests.mail_helpers import Attempt, auth_error

    outbox.script(Attempt(fail_at="login", error=auth_error()))
    started = to_awaiting(monkeypatch, fake_ai).started
    response = decide(started, "i1", "refund")
    assert response["statusCode"] == 200, response["body"]
    body = json_body(response)
    assert body["status"] == "ready" and body["items"][0]["decision"]["decision"] == "refund"
    assert body["emails"][0]["status"] == "failed"
    assert request_row(started)["emails"][0]["error_code"] == "smtp_auth"
