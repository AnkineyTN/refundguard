"""`RATE_ASSISTANT_PER_SHOP_DAY` is read by `config.py` and is in the template and in `infra.md` (B6a3)."""

from __future__ import annotations

import pytest

from app.config import ENV_VARS, ConfigError, Settings
from tests.seed.helpers import REPO_ROOT


def test_the_limit_defaults_to_30_and_is_read_from_the_environment() -> None:
    assert "RATE_ASSISTANT_PER_SHOP_DAY" in ENV_VARS
    assert Settings.from_env({}).rate_assistant_per_shop_day == 30
    assert Settings.from_env({"RATE_ASSISTANT_PER_SHOP_DAY": " 12 "}).rate_assistant_per_shop_day == 12
    assert Settings.from_env({"RATE_ASSISTANT_PER_SHOP_DAY": ""}).rate_assistant_per_shop_day == 30


@pytest.mark.parametrize("value", ["0", "-1", "abc", "1.5"])
def test_a_bad_limit_is_a_config_error(value: str) -> None:
    with pytest.raises(ConfigError, match="RATE_ASSISTANT_PER_SHOP_DAY"):
        Settings.from_env({"RATE_ASSISTANT_PER_SHOP_DAY": value})


def test_the_template_passes_the_parameter_to_the_api_function() -> None:
    template = (REPO_ROOT / "infra" / "template.yaml").read_text(encoding="utf-8")
    assert "RateAssistantPerShopDay:" in template
    assert "RATE_ASSISTANT_PER_SHOP_DAY: !Ref RateAssistantPerShopDay" in template
    parameter = template.split("RateAssistantPerShopDay:", 1)[1].split("\n  ExtraBeatEnabled:", 1)[0]
    assert 'Default: "30"' in parameter


def test_infra_md_documents_the_variable_next_to_the_other_rate_limits() -> None:
    text = (REPO_ROOT / "docs" / "contracts" / "infra.md").read_text(encoding="utf-8")
    line = next(line for line in text.splitlines() if line.startswith("- `ApiFunction` đặt thêm"))
    assert "`RATE_ASSISTANT_PER_SHOP_DAY` (30, tham số `RateAssistantPerShopDay`" in line
    assert "`RATE_REQUESTS_PER_IP_DAY`" in line and "`RATE_SESSIONS_PER_SHOP_DAY`" in line
