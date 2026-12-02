"""Sending the decision email (docs/contracts/api.md "Email quyết định cho người mua"; data.md `requests.emails`).

`deliver` runs after the decision and its `pending` email record are saved. It never raises and never changes the
answer of endpoint 15: whatever happens ends in the record being `sent`, `failed` or `not_sent`.

1. Stage `local`, or `EMAIL_SENDING_ENABLED=false`: `not_sent`, and no connection is opened.
2. Take a place of the shop limit, then of the recipient limit (`rate_limit`). A used up limit is `failed` with
   `rate_limited_shop` or `rate_limited_recipient`. A place is never given back, not even when SMTP fails.
3. Read the sender and the app password from SSM (kept in memory, like the signing key). A missing parameter is
   `failed` with `smtp_auth`.
4. Send through `smtplib`: `smtp.gmail.com:587`, `starttls()`, `login()`. One attempt has a total budget of 6 seconds by
   the clock, not 6 seconds per socket call: before every step the socket timeout is set to what is left, and when
   nothing is left the attempt stops. Only an error before `data()` is tried again, once (an error inside `data()` may
   come after the body went out, and a second try could send two emails); and not when the request has less than
   9 seconds left (6 for the attempt, 3 to save the result and the log).
5. Save the result on the record, conditional on `status = pending` and the `email_id`, and write the audit line.

Nothing here logs an address, the text of an email or the answer of the SMTP server (AGENTS.md rule 9; the answer of
Gmail may quote the address). The log line holds `request_id`, `shop_id`, `error_code` and `attempts` and nothing else,
and an exception is mapped to an `error_code` and then dropped.
"""

from __future__ import annotations

import contextlib
import logging
import smtplib
import ssl
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from email import policy
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from functools import cache
from typing import TYPE_CHECKING, Any, Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app import audit, clock, crypto, db, deadline, rate_limit
from app.config import Settings, get_settings
from app.decision_email import clean_shop_name, normalize_recipient
from app.errors import HttpError
from app.schemas.generated import ApiErrorCode, DecisionEmailErrorCode, DecisionEmailStatus, LogAction, LogActor
from app.signing_key import get_signing_key

if TYPE_CHECKING:
    from mypy_boto3_ssm.client import SSMClient

logger = logging.getLogger(__name__)

ATTEMPT_BUDGET_S = 6.0  # the whole of one attempt, by the clock
RETRY_MARGIN_S = 3.0  # kept for saving the result and the log after the second attempt
REQUEST_BUDGET_S = 29.0  # the timeout of ApiFunction (infra.md section 3)
MAX_ATTEMPTS = 2
PENDING_EXPIRES_AFTER_S = 120  # a record still `pending` after this long is read as failed (data.md)
_EHLO_NAME = "localhost"  # smtplib would ask DNS for the host's own name otherwise

_AUTH_CODES = frozenset({530, 534, 535})
_CLIENT_CONFIG = Config(connect_timeout=2, read_timeout=5, retries={"max_attempts": 2, "mode": "standard"})

monotonic: Callable[[], float] = time.monotonic  # a test replaces it to move the clock of one attempt


class SmtpConnection(Protocol):
    """The part of `smtplib.SMTP` used here, so a test can stand in for it."""

    sock: Any
    timeout: float

    def ehlo(self) -> tuple[int, bytes]: ...
    def starttls(self, *, context: ssl.SSLContext) -> tuple[int, bytes]: ...
    def login(self, user: str, password: str) -> tuple[int, bytes]: ...
    def mail(self, sender: str) -> tuple[int, bytes]: ...
    def rcpt(self, recip: str) -> tuple[int, bytes]: ...
    def data(self, msg: bytes) -> tuple[int, bytes]: ...
    def quit(self) -> tuple[int, bytes]: ...
    def close(self) -> None: ...


# `smtp_factory(host, port, timeout=..., local_hostname=...)` opens the connection. Tests replace it; nothing else
# in the app opens a socket to a mail server.
smtp_factory: Callable[..., SmtpConnection] = smtplib.SMTP


class MailError(Exception):
    """One attempt failed. `retryable` is true only for a failure before `data()`. The message is empty on purpose."""

    def __init__(self, code: DecisionEmailErrorCode, *, retryable: bool = False) -> None:
        super().__init__(code.value)
        self.code = code
        self.retryable = retryable


class CredentialsError(Exception):
    """The SMTP sender or password cannot be read from SSM. No message: nothing about the value."""


@dataclass(frozen=True, slots=True)
class Credentials:
    sender: str
    password: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class SendResult:
    error_code: DecisionEmailErrorCode | None
    attempts: int


# ------------------------------------------------------------------------------------------ credentials


def _ssm_value(client: SSMClient, name: str) -> str:
    try:
        response = client.get_parameter(Name=name, WithDecryption=True)
    except (ClientError, BotoCoreError):
        raise CredentialsError from None
    value = str(response.get("Parameter", {}).get("Value", "")).strip()
    if not value:
        raise CredentialsError
    return value


@cache
def _load_credentials(sender_param: str, password_param: str, region: str) -> Credentials:
    client: SSMClient = boto3.client("ssm", region_name=region, config=_CLIENT_CONFIG)
    return Credentials(sender=_ssm_value(client, sender_param), password=_ssm_value(client, password_param))


def get_credentials() -> Credentials:
    """The sender address and the app password, from memory after the first read. A failed read is not remembered."""
    settings = get_settings()
    return _load_credentials(settings.smtp_sender_param, settings.smtp_password_param, settings.aws_region)


def reset_cache() -> None:
    """Forget the credentials. Tests call this so each one reads its own moto SSM."""
    _load_credentials.cache_clear()


# ------------------------------------------------------------------------------------------- the message


def build_message(*, shop_name: str, sender: str, reply_to: str, recipient: str, subject: str, body_text: str) -> bytes:
    """The email as bytes. `EmailMessage` with the SMTP policy encodes the names and the subject (RFC 2047) and the
    body (UTF-8, base64); `clean_shop_name` has already taken line breaks and control characters out of the name."""
    message = EmailMessage(policy=policy.SMTP)
    message["From"] = Address(display_name=f"{clean_shop_name(shop_name)} qua Thật Không?", addr_spec=sender)
    message["To"] = Address(addr_spec=recipient)
    message["Reply-To"] = Address(addr_spec=reply_to)
    message["Subject"] = subject
    message["Date"] = format_datetime(clock.now())
    message["Message-ID"] = make_msgid(domain="thatkhong.local")
    message.set_content(body_text, charset="utf-8", cte="base64")
    return message.as_bytes()


# ------------------------------------------------------------------------------------------- one attempt


def _error_for_code(code: int) -> MailError:
    if code in _AUTH_CODES:
        return MailError(DecisionEmailErrorCode.smtp_auth)
    if 500 <= code <= 599:
        return MailError(DecisionEmailErrorCode.smtp_rejected)
    return MailError(DecisionEmailErrorCode.smtp_unavailable, retryable=True)


def _map_error(error: Exception, *, in_data: bool) -> MailError:
    """The `error_code` of an exception. The exception itself is dropped here: its text may hold the address."""
    if in_data:  # the body may have gone out: never again
        return MailError(DecisionEmailErrorCode.smtp_unavailable)
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return MailError(DecisionEmailErrorCode.smtp_auth)
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        codes = [int(code) for code, _ in error.recipients.values()]
        return _error_for_code(codes[0] if codes else 550)
    if isinstance(error, smtplib.SMTPResponseException):
        return _error_for_code(int(error.smtp_code))
    if isinstance(error, smtplib.SMTPServerDisconnected | OSError):  # a timeout and a TLS error are OSErrors
        return MailError(DecisionEmailErrorCode.smtp_unavailable, retryable=True)
    return MailError(DecisionEmailErrorCode.smtp_unavailable)


def _attempt(settings: Settings, credentials: Credentials, recipient: str, message: bytes) -> None:
    """One try. Raises `MailError`; returns when the server accepted the message."""
    deadline = monotonic() + ATTEMPT_BUDGET_S

    def left() -> float:
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise MailError(DecisionEmailErrorCode.smtp_unavailable, retryable=True)
        return remaining

    def arm(smtp: SmtpConnection) -> None:
        remaining = left()
        smtp.timeout = remaining
        if smtp.sock is not None:
            smtp.sock.settimeout(remaining)

    smtp: SmtpConnection | None = None
    in_data = False
    try:
        smtp = smtp_factory(settings.smtp_host, settings.smtp_port, timeout=left(), local_hostname=_EHLO_NAME)
        arm(smtp)
        smtp.ehlo()
        arm(smtp)
        smtp.starttls(context=ssl.create_default_context())
        arm(smtp)
        smtp.ehlo()
        arm(smtp)
        smtp.login(credentials.sender, credentials.password)
        arm(smtp)
        code, _ = smtp.mail(credentials.sender)
        if code != 250:
            raise _error_for_code(code)
        arm(smtp)
        code, _ = smtp.rcpt(recipient)
        if code not in (250, 251):
            raise _error_for_code(code)
        arm(smtp)
        in_data = True
        smtp.data(message)
    except MailError as error:
        if in_data:
            raise MailError(DecisionEmailErrorCode.smtp_unavailable) from None
        raise error from None
    except Exception as error:  # noqa: BLE001  mapped to a code; the text of the error is never kept
        raise _map_error(error, in_data=in_data) from None
    finally:
        if smtp is not None:
            _close(smtp)


def _close(smtp: SmtpConnection) -> None:
    """Close the socket, and never raise: the result of the attempt is already known."""
    with contextlib.suppress(Exception):
        smtp.close()


def send(
    credentials: Credentials, recipient: str, message: bytes, *, request_remaining_s: Callable[[], float]
) -> SendResult:
    """Send with at most `MAX_ATTEMPTS` tries (see the module text for when the second one is opened)."""
    settings = get_settings()
    attempts = 0
    while True:
        attempts += 1
        try:
            _attempt(settings, credentials, recipient, message)
        except MailError as error:
            may_retry = (
                error.retryable
                and attempts < MAX_ATTEMPTS
                and request_remaining_s() >= ATTEMPT_BUDGET_S + RETRY_MARGIN_S
            )
            if may_retry:
                continue
            return SendResult(error.code, attempts)
        return SendResult(None, attempts)


# --------------------------------------------------------------------------------------- the record


def _finish(
    shop_id: str,
    request_id: str,
    email_id: str,
    *,
    status: DecisionEmailStatus,
    error_code: DecisionEmailErrorCode | None,
    attempts: int,
) -> bool:
    """Save the result on the record `email_id`, only while it is still `pending`. The position of the record is
    read again from the row (an older record may have been dropped meanwhile). False when the record is no longer
    there or no longer `pending`: someone else finished it, and that result stays."""
    sent_at = clock.iso_utc(clock.now()) if status == DecisionEmailStatus.sent else None
    for _ in range(3):
        row = db.get_item("requests", {"shop_id": shop_id, "request_id": request_id}, attributes=["emails"])
        emails: list[dict[str, Any]] = (row or {}).get("emails") or []
        index = next((n for n, record in enumerate(emails) if record.get("email_id") == email_id), None)
        if index is None or emails[index].get("status") != DecisionEmailStatus.pending.value:
            return False
        target = f"#em[{index}]"
        try:
            db.table("requests").update_item(
                Key={"shop_id": shop_id, "request_id": request_id},
                UpdateExpression=(
                    f"SET {target}.#st = :st, {target}.#ec = :ec, {target}.#at = :at, {target}.#sa = :sa"
                ),
                ConditionExpression=f"{target}.#id = :id AND {target}.#st = :pending",
                ExpressionAttributeNames={
                    "#em": "emails",
                    "#st": "status",
                    "#ec": "error_code",
                    "#at": "attempts",
                    "#sa": "sent_at",
                    "#id": "email_id",
                },
                ExpressionAttributeValues={
                    ":st": status.value,
                    ":ec": None if error_code is None else error_code.value,
                    ":at": attempts,
                    ":sa": sent_at,
                    ":id": email_id,
                    ":pending": DecisionEmailStatus.pending.value,
                },
            )
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
            continue  # the list moved under us: find the record again
        return True
    return False


def _log_result(request_id: str, shop_id: str, error_code: DecisionEmailErrorCode | None, attempts: int) -> None:
    logger.info(
        "decision_email_result request_id=%s shop_id=%s error_code=%s attempts=%s",
        request_id,
        shop_id,
        "none" if error_code is None else error_code.value,
        attempts,
    )


def _take_places(shop_id: str, recipient: str, settings: Settings) -> DecisionEmailErrorCode | None:
    """Take a place of the shop limit and then of the recipient limit; the error code of the one that is used up.
    Places are not given back (no `Holds.release_all`): sending is what the limits count, and a failed send may still
    have cost the shop one."""
    holds = rate_limit.Holds()
    try:
        holds.reserve(rate_limit.EMAILS, shop_id, settings.rate_emails_per_shop_day)
    except HttpError as error:
        if error.code != ApiErrorCode.rate_limited:
            raise
        return DecisionEmailErrorCode.rate_limited_shop
    scope = crypto.keyed_hash(get_signing_key(), normalize_recipient(recipient))
    try:
        holds.reserve(rate_limit.EMAIL_TO, scope, settings.rate_emails_per_recipient_day)
    except HttpError as error:
        if error.code != ApiErrorCode.rate_limited:
            raise
        return DecisionEmailErrorCode.rate_limited_recipient
    return None


def deliver(
    *,
    shop_id: str,
    request_id: str,
    buyer_email: str,
    record: Mapping[str, Any],
    shop_name: str,
    reply_to: str,
    request_started_at: float,
) -> None:
    """Send the email of `record` (the `pending` record just saved) and save the result. Never raises.

    The second attempt needs 9 seconds left. They are read from the deadline of the Lambda invocation
    (`app.deadline`); `request_started_at` (`monotonic()` at the start of the request) is the fallback when there is
    none, and then 29 seconds are counted from it.
    """
    email_id = str(record["email_id"])
    result = SendResult(DecisionEmailErrorCode.smtp_unavailable, 0)
    status = DecisionEmailStatus.failed
    try:
        settings = get_settings()
        if not settings.sends_email:
            status, result = DecisionEmailStatus.not_sent, SendResult(None, 0)
        else:
            limit_error = _take_places(shop_id, buyer_email, settings)
            if limit_error is not None:
                result = SendResult(limit_error, 0)
            else:
                result = _send_record(record, buyer_email, shop_name, reply_to, request_started_at)
                status = DecisionEmailStatus.failed if result.error_code else DecisionEmailStatus.sent
    except Exception:  # noqa: BLE001  endpoint 15 answers 200 whatever happens here; the log line has the code only
        status, result = DecisionEmailStatus.failed, SendResult(DecisionEmailErrorCode.smtp_unavailable, 0)
    _log_result(request_id, shop_id, result.error_code, result.attempts)
    try:
        saved = _finish(
            shop_id, request_id, email_id, status=status, error_code=result.error_code, attempts=result.attempts
        )
    except Exception:  # noqa: BLE001  the record stays `pending` and is read as failed after 2 minutes
        return
    if saved and status != DecisionEmailStatus.not_sent:
        count = len(record["item_ids"])
        if status == DecisionEmailStatus.sent:
            action, text = LogAction.email_sent, f"Đã gửi email quyết định cho {count} sản phẩm."
        else:
            action, text = LogAction.email_failed, f"Chưa gửi được email quyết định cho {count} sản phẩm."
        audit.record_best_effort(shop_id, request_id, LogActor.system, action, text)


def _send_record(
    record: Mapping[str, Any], buyer_email: str, shop_name: str, reply_to: str, request_started_at: float
) -> SendResult:
    try:
        credentials = get_credentials()
    except CredentialsError:
        return SendResult(DecisionEmailErrorCode.smtp_auth, 0)
    try:
        message = build_message(
            shop_name=shop_name,
            sender=credentials.sender,
            reply_to=reply_to,
            recipient=buyer_email,
            subject=str(record["subject"]),
            body_text=str(record["body_text"]),
        )
    except Exception:  # noqa: BLE001  an address that cannot be written as a header: nothing to send
        return SendResult(DecisionEmailErrorCode.smtp_rejected, 0)

    def request_remaining_s() -> float:
        # The real time the Lambda has left (cold start, cookie check and loading included); without a context
        # (a test, a local run) it is the 29 seconds counted from the start of the request.
        left = deadline.remaining_s()
        return REQUEST_BUDGET_S - (monotonic() - request_started_at) if left is None else left

    return send(credentials, buyer_email, message, request_remaining_s=request_remaining_s)
