"""Runtime settings, read from the environment (docs/contracts/infra.md section 3).

Every variable has a default that is safe for a local run: a `tk-local-` table prefix (so a laptop can never
reach the tables of a deployed stage), no origin secret (the X-Origin-Verify check is skipped) and the `fake`
AI runtime. `get_settings()` reads the environment on every call; that is a handful of dictionary lookups.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Literal, cast, get_args

AiRuntime = Literal["agentcore", "lambda", "fake"]
AI_RUNTIMES: tuple[str, ...] = get_args(AiRuntime)

# The variables this service reads on top of the AWS ones (AWS_REGION, AWS_ENDPOINT_URL, credentials).
# `.env.example` lists the same names; tests/test_config.py keeps the two in step.
ENV_VARS: tuple[str, ...] = (
    "STAGE",
    "TABLE_PREFIX",
    "MEDIA_BUCKET",
    "PUBLIC_BASE_URL",
    "SESSION_KEY_PARAM",
    "ORIGIN_VERIFY_SECRET",
    "AI_RUNTIME",
    "AI_FUNCTION_NAME",
    "AI_AGENT_RUNTIME_ARN",
    "PIPELINE_FUNCTION_NAME",
    "DAILY_COST_SOFT_USD",
    "DAILY_COST_HARD_USD",
    "APP_VERSION",
    "COST_EST_CHECK_BEAT_MICROS",
    "COST_EST_ASSESS_STRONG_MICROS",
    "COST_EST_ASSESS_FAST_MICROS",
    "AI_INVOKE_TIMEOUT_S",
    "ASSESS_CONCURRENCY",
    "RATE_REQUESTS_PER_IP_DAY",
    "RATE_SESSIONS_PER_SHOP_DAY",
    "RATE_IMAGES_PER_SHOP_DAY",
    "RATE_ASSISTANT_PER_SHOP_DAY",
    "EXTRA_BEAT_ENABLED",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_SENDER_PARAM",
    "SMTP_PASSWORD_PARAM",
    "EMAIL_SENDING_ENABLED",
    "RATE_EMAILS_PER_SHOP_DAY",
    "RATE_EMAILS_PER_RECIPIENT_DAY",
)

DEFAULT_TABLE_PREFIX = "tk-local-"
DEFAULT_REGION = "ap-southeast-2"
DEFAULT_APP_VERSION = "0.1.0"
MAX_APP_VERSION_LENGTH = 40  # contracts/api-common.schema.json#/$defs/health
# Defaults of the optional variables of infra.md section 3 (A1 tunes the cost estimates from real measurements).
DEFAULT_COST_EST_CHECK_BEAT_MICROS = 500
DEFAULT_COST_EST_ASSESS_STRONG_MICROS = 25_000
DEFAULT_COST_EST_ASSESS_FAST_MICROS = 1_500
DEFAULT_AI_INVOKE_TIMEOUT_S = 25  # inside the 29 s of API Gateway
DEFAULT_ASSESS_CONCURRENCY = 3  # C3b: how many `assess` calls PipelineFunction runs at the same time
# C4: daily limits (api.md section 2). Loose on purpose: judges may share one Wi-Fi; the daily cost cap is the real limit.
DEFAULT_RATE_REQUESTS_PER_IP_DAY = 20
DEFAULT_RATE_SESSIONS_PER_SHOP_DAY = 40
DEFAULT_RATE_IMAGES_PER_SHOP_DAY = 60
DEFAULT_RATE_ASSISTANT_PER_SHOP_DAY = 30  # B6a3: questions to the seller's assistant per shop per day (endpoint 32)
# E2: the decision email (api.md "Email quyết định cho người mua"): Gmail over STARTTLS, and two daily limits that only
# turn an email into `failed`, never into a 429.
DEFAULT_SMTP_HOST = "smtp.gmail.com"
DEFAULT_SMTP_PORT = 587
DEFAULT_RATE_EMAILS_PER_SHOP_DAY = 50
DEFAULT_RATE_EMAILS_PER_RECIPIENT_DAY = 5
LOCAL_STAGE = "local"


class ConfigError(ValueError):
    """The environment holds a value this service cannot use. The message names the variable, never its value."""


@dataclass(frozen=True, slots=True)
class Settings:
    stage: str
    table_prefix: str
    media_bucket: str
    public_base_url: str
    session_key_param: str
    origin_verify_secret: str = field(repr=False)  # a secret: keep it out of every repr and log line
    ai_runtime: AiRuntime
    ai_function_name: str
    ai_agent_runtime_arn: str
    pipeline_function_name: str
    daily_cost_soft_usd: Decimal
    daily_cost_hard_usd: Decimal
    app_version: str
    aws_region: str
    # C2c: estimates of the cost of one model call, in micro-USD, and how long the API waits for the AI function.
    cost_est_check_beat_micros: int = DEFAULT_COST_EST_CHECK_BEAT_MICROS
    cost_est_assess_strong_micros: int = DEFAULT_COST_EST_ASSESS_STRONG_MICROS
    cost_est_assess_fast_micros: int = DEFAULT_COST_EST_ASSESS_FAST_MICROS
    ai_invoke_timeout_s: int = DEFAULT_AI_INVOKE_TIMEOUT_S
    assess_concurrency: int = DEFAULT_ASSESS_CONCURRENCY
    # C4: requests per IP per day, capture sessions per shop per day, product-image uploads per shop per day.
    rate_requests_per_ip_day: int = DEFAULT_RATE_REQUESTS_PER_IP_DAY
    rate_sessions_per_shop_day: int = DEFAULT_RATE_SESSIONS_PER_SHOP_DAY
    rate_images_per_shop_day: int = DEFAULT_RATE_IMAGES_PER_SHOP_DAY
    rate_assistant_per_shop_day: int = DEFAULT_RATE_ASSISTANT_PER_SHOP_DAY
    # A7a3: the P1 extra beat (api.md section 6). Off by default, so a deploy without it behaves as before.
    extra_beat_enabled: bool = False
    # E2: where the decision email goes out (infra.md section 3). The two parameters are SSM names, not values.
    smtp_host: str = DEFAULT_SMTP_HOST
    smtp_port: int = DEFAULT_SMTP_PORT
    smtp_sender_param: str = "/thatkhong/local/smtp-sender"
    smtp_password_param: str = "/thatkhong/local/smtp-app-password"
    email_sending_enabled: bool = True
    rate_emails_per_shop_day: int = DEFAULT_RATE_EMAILS_PER_SHOP_DAY
    rate_emails_per_recipient_day: int = DEFAULT_RATE_EMAILS_PER_RECIPIENT_DAY

    @property
    def sends_email(self) -> bool:
        """Whether a decision email is really sent. The local stage never sends, whatever the switch says."""
        return self.email_sending_enabled and self.stage != LOCAL_STAGE

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Settings:
        def text(name: str, default: str = "") -> str:
            return env.get(name, "").strip() or default

        stage = text("STAGE", "local")
        ai_runtime = text("AI_RUNTIME", "fake").lower()
        if ai_runtime not in AI_RUNTIMES:
            raise ConfigError(f"AI_RUNTIME must be one of: {', '.join(AI_RUNTIMES)}")
        return cls(
            stage=stage,
            table_prefix=text("TABLE_PREFIX", DEFAULT_TABLE_PREFIX),
            media_bucket=text("MEDIA_BUCKET", "tk-local-media"),
            public_base_url=text("PUBLIC_BASE_URL", "http://localhost:5173").rstrip("/"),
            session_key_param=text("SESSION_KEY_PARAM", f"/thatkhong/{stage}/session-signing-key"),
            origin_verify_secret=text("ORIGIN_VERIFY_SECRET"),
            ai_runtime=cast(AiRuntime, ai_runtime),
            ai_function_name=text("AI_FUNCTION_NAME"),
            ai_agent_runtime_arn=text("AI_AGENT_RUNTIME_ARN"),
            pipeline_function_name=text("PIPELINE_FUNCTION_NAME"),
            daily_cost_soft_usd=_usd(env, "DAILY_COST_SOFT_USD", "0.9"),
            daily_cost_hard_usd=_usd(env, "DAILY_COST_HARD_USD", "1.2"),
            # The health contract caps the version at 40 characters; a longer label is cut, not an outage.
            app_version=text("APP_VERSION", DEFAULT_APP_VERSION)[:MAX_APP_VERSION_LENGTH],
            aws_region=text("AWS_REGION") or text("AWS_DEFAULT_REGION", DEFAULT_REGION),
            cost_est_check_beat_micros=_count(env, "COST_EST_CHECK_BEAT_MICROS", DEFAULT_COST_EST_CHECK_BEAT_MICROS),
            cost_est_assess_strong_micros=_count(
                env, "COST_EST_ASSESS_STRONG_MICROS", DEFAULT_COST_EST_ASSESS_STRONG_MICROS
            ),
            cost_est_assess_fast_micros=_count(env, "COST_EST_ASSESS_FAST_MICROS", DEFAULT_COST_EST_ASSESS_FAST_MICROS),
            ai_invoke_timeout_s=_count(env, "AI_INVOKE_TIMEOUT_S", DEFAULT_AI_INVOKE_TIMEOUT_S, minimum=1),
            assess_concurrency=_count(env, "ASSESS_CONCURRENCY", DEFAULT_ASSESS_CONCURRENCY, minimum=1),
            rate_requests_per_ip_day=_count(
                env, "RATE_REQUESTS_PER_IP_DAY", DEFAULT_RATE_REQUESTS_PER_IP_DAY, minimum=1
            ),
            rate_sessions_per_shop_day=_count(
                env, "RATE_SESSIONS_PER_SHOP_DAY", DEFAULT_RATE_SESSIONS_PER_SHOP_DAY, minimum=1
            ),
            rate_images_per_shop_day=_count(
                env, "RATE_IMAGES_PER_SHOP_DAY", DEFAULT_RATE_IMAGES_PER_SHOP_DAY, minimum=1
            ),
            rate_assistant_per_shop_day=_count(
                env, "RATE_ASSISTANT_PER_SHOP_DAY", DEFAULT_RATE_ASSISTANT_PER_SHOP_DAY, minimum=1
            ),
            extra_beat_enabled=_flag(env, "EXTRA_BEAT_ENABLED"),
            smtp_host=text("SMTP_HOST", DEFAULT_SMTP_HOST),
            smtp_port=_count(env, "SMTP_PORT", DEFAULT_SMTP_PORT, minimum=1),
            smtp_sender_param=text("SMTP_SENDER_PARAM", f"/thatkhong/{stage}/smtp-sender"),
            smtp_password_param=text("SMTP_PASSWORD_PARAM", f"/thatkhong/{stage}/smtp-app-password"),
            email_sending_enabled=_flag(env, "EMAIL_SENDING_ENABLED", default=True),
            rate_emails_per_shop_day=_count(
                env, "RATE_EMAILS_PER_SHOP_DAY", DEFAULT_RATE_EMAILS_PER_SHOP_DAY, minimum=1
            ),
            rate_emails_per_recipient_day=_count(
                env, "RATE_EMAILS_PER_RECIPIENT_DAY", DEFAULT_RATE_EMAILS_PER_RECIPIENT_DAY, minimum=1
            ),
        )


def _usd(env: Mapping[str, str], name: str, default: str) -> Decimal:
    raw = env.get(name, "").strip() or default
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise ConfigError(f"{name} must be a non-negative decimal number") from None
    if not value.is_finite() or value < 0:
        raise ConfigError(f"{name} must be a non-negative decimal number")
    return value


def _flag(env: Mapping[str, str], name: str, *, default: bool = False) -> bool:
    """`true` or `false` (any case); empty or unset is `default` (`false` unless the caller says otherwise)."""
    raw = env.get(name, "").strip().lower()
    if raw == "":
        return default
    if raw == "false":
        return False
    if raw == "true":
        return True
    raise ConfigError(f"{name} must be true or false")


def _count(env: Mapping[str, str], name: str, default: int, *, minimum: int = 0) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    if not raw.isascii() or not raw.isdigit() or int(raw) < minimum:
        raise ConfigError(f"{name} must be a whole number of at least {minimum}")
    return int(raw)


def get_settings() -> Settings:
    return Settings.from_env(os.environ)
