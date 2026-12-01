"""The decision email variables agree in `config.py`, `docs/contracts/infra.md` and `infra/template.yaml` (E2)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.config import ENV_VARS, ConfigError, Settings

REPO_ROOT = Path(__file__).resolve().parents[3]
EMAIL_ENV_VARS = {
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_SENDER_PARAM",
    "SMTP_PASSWORD_PARAM",
    "EMAIL_SENDING_ENABLED",
    "RATE_EMAILS_PER_SHOP_DAY",
    "RATE_EMAILS_PER_RECIPIENT_DAY",
}


def _infra_md_block() -> str:
    lines = (REPO_ROOT / "docs" / "contracts" / "infra.md").read_text(encoding="utf-8").splitlines()
    start = next(n for n, line in enumerate(lines) if line.startswith("- **Email quyết định"))
    end = next(n for n in range(start + 1, len(lines)) if lines[n].startswith("- "))
    return "\n".join(lines[start:end])


def _template() -> str:
    return (REPO_ROOT / "infra" / "template.yaml").read_text(encoding="utf-8")


def _function(template: str, name: str) -> str:
    """The text of one function resource: from `  <name>:` to the next resource at the same indent."""
    start = template.index(f"\n  {name}:\n")
    match = re.search(r"\n  [A-Za-z]+:\n", template[start + 1 :])
    return template[start : start + 1 + match.start()] if match else template[start:]


def test_the_email_variables_are_in_config_and_in_the_infra_md_block() -> None:
    assert EMAIL_ENV_VARS <= set(ENV_VARS)
    documented = set(re.findall(r"`([A-Z][A-Z0-9_]+)`", _infra_md_block()))
    assert documented == EMAIL_ENV_VARS


def test_the_template_sets_the_email_variables_on_the_api_function_only() -> None:
    template = _template()
    api, pipeline = _function(template, "ApiFunction"), _function(template, "PipelineFunction")
    for name in EMAIL_ENV_VARS:
        assert re.search(rf"^\s+{name}: ", api, flags=re.MULTILINE), name
        assert f"{name}:" not in pipeline, name
    assert "SMTP_SENDER_PARAM: !Sub /thatkhong/${Stage}/smtp-sender" in api
    assert "SMTP_PASSWORD_PARAM: !Sub /thatkhong/${Stage}/smtp-app-password" in api
    assert "EMAIL_SENDING_ENABLED: !Ref EmailSendingEnabled" in api
    assert 'RATE_EMAILS_PER_SHOP_DAY: "50"' in api and 'RATE_EMAILS_PER_RECIPIENT_DAY: "5"' in api


def test_the_template_has_the_email_switch_on_by_default() -> None:
    template = _template()
    block = template[template.index("\n  EmailSendingEnabled:\n") :].split("\n\n", 1)[0]
    assert 'Default: "true"' in block and 'AllowedValues: ["true", "false"]' in block


def test_the_api_function_may_read_exactly_the_two_smtp_parameters_and_gets_no_other_new_permission() -> None:
    api = _function(_template(), "ApiFunction")
    statement = api[api.index("Sid: ReadSmtpParameters") :]
    statement = statement.split("\n        - ", 1)[0]
    assert "Action: ssm:GetParameter\n" in statement
    resources = re.findall(r"- !Sub (arn:\S+)", statement)
    assert resources == [
        "arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter/thatkhong/${Stage}/smtp-sender",
        "arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter/thatkhong/${Stage}/smtp-app-password",
    ]
    assert re.findall(r"Sid: (\w+)", api) == [
        "DynamoDbTables",
        "MediaObjects",
        "MediaList",
        "InvokeAiAndPipeline",
        "ReadSessionKey",
        "ReadSmtpParameters",
        "InvokeAgentRuntime",
    ]
    assert "smtp-" not in _function(_template(), "PipelineFunction")
    assert "kms:" not in api


# ------------------------------------------------------------------------------------------- Settings


def test_the_defaults_are_gmail_on_587_with_50_and_5_a_day() -> None:
    settings = Settings.from_env({"STAGE": "prod"})
    assert (settings.smtp_host, settings.smtp_port) == ("smtp.gmail.com", 587)
    assert settings.smtp_sender_param == "/thatkhong/prod/smtp-sender"
    assert settings.smtp_password_param == "/thatkhong/prod/smtp-app-password"
    assert settings.email_sending_enabled is True and settings.sends_email is True
    assert (settings.rate_emails_per_shop_day, settings.rate_emails_per_recipient_day) == (50, 5)


def test_a_local_run_never_sends_whatever_the_switch_says() -> None:
    assert Settings.from_env({}).sends_email is False
    assert Settings.from_env({"EMAIL_SENDING_ENABLED": "true"}).sends_email is False
    assert Settings.from_env({"STAGE": "dev", "EMAIL_SENDING_ENABLED": "FALSE"}).sends_email is False


def test_the_email_variables_can_be_set_from_the_environment() -> None:
    settings = Settings.from_env(
        {
            "STAGE": "dev",
            "SMTP_HOST": "mail.example.net",
            "SMTP_PORT": "2525",
            "SMTP_SENDER_PARAM": "/x/sender",
            "SMTP_PASSWORD_PARAM": "/x/password",
            "RATE_EMAILS_PER_SHOP_DAY": "7",
            "RATE_EMAILS_PER_RECIPIENT_DAY": "2",
        }
    )
    assert (settings.smtp_host, settings.smtp_port) == ("mail.example.net", 2525)
    assert (settings.smtp_sender_param, settings.smtp_password_param) == ("/x/sender", "/x/password")
    assert (settings.rate_emails_per_shop_day, settings.rate_emails_per_recipient_day) == (7, 2)


@pytest.mark.parametrize(
    "bad",
    [{"SMTP_PORT": "0"}, {"SMTP_PORT": "abc"}, {"RATE_EMAILS_PER_SHOP_DAY": "0"}, {"EMAIL_SENDING_ENABLED": "maybe"}],
)
def test_a_bad_email_variable_is_a_config_error(bad: dict[str, str]) -> None:
    with pytest.raises(ConfigError):
        Settings.from_env({"STAGE": "dev", **bad})
