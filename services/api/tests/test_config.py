"""app.config reads the environment variables of docs/contracts/infra.md section 3, with safe local defaults."""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

import pytest

from app.config import ENV_VARS, ConfigError, Settings, get_settings
from tests.contract_schema import REPO_ROOT

API_DIR = Path(__file__).resolve().parents[1]

# infra.md section 3: variables of ApiFunction and PipelineFunction.
INFRA_ENV_VARS = {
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
}


def test_defaults_are_safe_for_a_local_run() -> None:
    settings = Settings.from_env({})
    assert settings.stage == "local"
    assert settings.table_prefix == "tk-local-"  # never a real stage, so a local run cannot touch prod tables
    assert settings.media_bucket == "tk-local-media"
    assert settings.public_base_url == "http://localhost:5173"
    assert settings.session_key_param == "/thatkhong/local/session-signing-key"
    assert settings.origin_verify_secret == ""  # empty: the X-Origin-Verify check is skipped
    assert settings.ai_runtime == "fake"
    assert settings.ai_function_name == ""
    assert settings.ai_agent_runtime_arn == ""
    assert settings.pipeline_function_name == ""
    assert settings.daily_cost_soft_usd == Decimal("0.9")
    assert settings.daily_cost_hard_usd == Decimal("1.2")
    assert settings.app_version == "0.1.0"
    assert settings.aws_region == "ap-southeast-2"


def test_every_variable_is_read() -> None:
    env = {
        "STAGE": "prod",
        "TABLE_PREFIX": "tk-prod-",
        "MEDIA_BUCKET": "tk-prod-media-123456789012",
        "PUBLIC_BASE_URL": "https://d111111abcdef8.cloudfront.net",
        "SESSION_KEY_PARAM": "/thatkhong/prod/session-signing-key",
        "ORIGIN_VERIFY_SECRET": "s3cret-value",
        "AI_RUNTIME": "lambda",
        "AI_FUNCTION_NAME": "tk-prod-ai",
        "AI_AGENT_RUNTIME_ARN": "arn:aws:bedrock-agentcore:ap-southeast-2:123456789012:runtime/x",
        "PIPELINE_FUNCTION_NAME": "tk-prod-pipeline",
        "DAILY_COST_SOFT_USD": "0.5",
        "DAILY_COST_HARD_USD": "2",
        "APP_VERSION": "1.4.2",
        "AWS_REGION": "us-east-1",
    }
    settings = Settings.from_env(env)
    assert settings.stage == "prod"
    assert settings.table_prefix == "tk-prod-"
    assert settings.media_bucket == "tk-prod-media-123456789012"
    assert settings.public_base_url == "https://d111111abcdef8.cloudfront.net"
    assert settings.session_key_param == "/thatkhong/prod/session-signing-key"
    assert settings.origin_verify_secret == "s3cret-value"
    assert settings.ai_runtime == "lambda"
    assert settings.ai_function_name == "tk-prod-ai"
    assert settings.ai_agent_runtime_arn.endswith("runtime/x")
    assert settings.pipeline_function_name == "tk-prod-pipeline"
    assert settings.daily_cost_soft_usd == Decimal("0.5")
    assert settings.daily_cost_hard_usd == Decimal(2)
    assert settings.app_version == "1.4.2"
    assert settings.aws_region == "us-east-1"


def test_session_key_param_follows_the_stage_when_not_given() -> None:
    assert Settings.from_env({"STAGE": "dev"}).session_key_param == "/thatkhong/dev/session-signing-key"


def test_table_prefix_does_not_follow_the_stage() -> None:
    assert Settings.from_env({"STAGE": "prod"}).table_prefix == "tk-local-"


def test_empty_values_count_as_unset() -> None:
    env = {"TABLE_PREFIX": "", "PUBLIC_BASE_URL": " ", "AI_RUNTIME": "", "APP_VERSION": "", "STAGE": ""}
    settings = Settings.from_env(env)
    assert settings.table_prefix == "tk-local-"
    assert settings.public_base_url == "http://localhost:5173"
    assert settings.ai_runtime == "fake"
    assert settings.app_version == "0.1.0"
    assert settings.stage == "local"


def test_public_base_url_has_no_trailing_slash() -> None:
    assert Settings.from_env({"PUBLIC_BASE_URL": "https://x.example.net//"}).public_base_url == "https://x.example.net"


def test_origin_secret_is_trimmed() -> None:
    assert Settings.from_env({"ORIGIN_VERIFY_SECRET": " abc \n"}).origin_verify_secret == "abc"


def test_region_precedence() -> None:
    assert Settings.from_env({"AWS_DEFAULT_REGION": "eu-west-1"}).aws_region == "eu-west-1"
    assert Settings.from_env({"AWS_DEFAULT_REGION": "eu-west-1", "AWS_REGION": "us-east-2"}).aws_region == "us-east-2"


def test_app_version_is_cut_to_what_the_health_contract_allows() -> None:
    assert len(Settings.from_env({"APP_VERSION": "v" * 60}).app_version) == 40


@pytest.mark.parametrize("value", ["agentcore", "lambda", "fake", "LAMBDA"])
def test_ai_runtime_accepts_the_three_runtimes(value: str) -> None:
    assert Settings.from_env({"AI_RUNTIME": value}).ai_runtime == value.lower()


def test_unknown_ai_runtime_is_a_config_error() -> None:
    with pytest.raises(ConfigError, match="AI_RUNTIME"):
        Settings.from_env({"AI_RUNTIME": "bedrock"})


@pytest.mark.parametrize("value", ["abc", "-1", "NaN", "Infinity", "1,5"])
def test_bad_cost_cap_is_a_config_error_that_does_not_echo_the_value(value: str) -> None:
    with pytest.raises(ConfigError) as caught:
        Settings.from_env({"DAILY_COST_HARD_USD": value})
    assert "DAILY_COST_HARD_USD" in str(caught.value)
    assert value not in str(caught.value)


def test_repr_hides_the_origin_secret() -> None:
    settings = Settings.from_env({"ORIGIN_VERIFY_SECRET": "super-secret-value"})
    assert "super-secret-value" not in repr(settings)
    assert "super-secret-value" not in str(settings)


def test_get_settings_reads_the_environment_each_time(monkeypatch: pytest.MonkeyPatch) -> None:
    assert get_settings().table_prefix == "tk-test-"  # set by tests/conftest.py
    monkeypatch.setenv("TABLE_PREFIX", "tk-other-")
    assert get_settings().table_prefix == "tk-other-"


def test_env_vars_cover_infra_md_section_3() -> None:
    assert INFRA_ENV_VARS <= set(ENV_VARS)
    assert "APP_VERSION" in ENV_VARS


def test_infra_md_variable_list_has_not_drifted() -> None:
    """The set above is copied from docs/contracts/infra.md; fail if the doc adds a variable we do not read."""
    text = (REPO_ROOT / "docs" / "contracts" / "infra.md").read_text(encoding="utf-8")
    line = next(line for line in text.splitlines() if line.startswith("- `ApiFunction`, `PipelineFunction`:"))
    documented = set(re.findall(r"`([A-Z][A-Z0-9_]+)`", line))
    assert documented == INFRA_ENV_VARS


def test_env_example_names_every_variable_config_py_reads() -> None:
    """A variable `config.py` reads but `.env.example` lacks (assigned or in a `# NAME=` comment) turns this red."""
    source = (API_DIR / "app" / "config.py").read_text(encoding="utf-8")
    read = set(re.findall(r"\b(?:text|_count|_usd|_flag)\((?:env, )?\"([A-Z][A-Z0-9_]+)\"", source))
    read |= set(ENV_VARS)
    read -= {"AWS_REGION", "AWS_DEFAULT_REGION"}  # read for boto3's sake and listed as comments; not app settings
    assert {"SMTP_SENDER_PARAM", "EMAIL_SENDING_ENABLED", "RATE_EMAILS_PER_SHOP_DAY"} <= read  # the scan found them
    text = (API_DIR / ".env.example").read_text(encoding="utf-8")
    named = set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=", text, flags=re.MULTILINE))
    assert sorted(read - named) == []


def test_env_example_lists_the_variables_without_real_secrets() -> None:
    lines = (API_DIR / ".env.example").read_text(encoding="utf-8").splitlines()
    assignments = dict(
        line.split("=", 1) for line in lines if line.strip() and not line.lstrip().startswith("#") and "=" in line
    )
    assert INFRA_ENV_VARS | {"APP_VERSION"} <= set(assignments)
    assert assignments["ORIGIN_VERIFY_SECRET"] == ""
    text = "\n".join(lines)
    assert not re.search(r"AKIA[0-9A-Z]{16}|sk-ant-|aws_secret_access_key", text, flags=re.IGNORECASE)
    # The Anthropic key belongs to services/ai and never to this service.
    assert "ANTHROPIC" not in text.upper()
