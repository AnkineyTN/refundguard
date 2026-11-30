"""`.github/workflows/seed.yml`: manual run, access key secrets like deploy.yml, inputs, and no secret in the output."""

from __future__ import annotations

import re
import shutil
import subprocess
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]

from tests.seed.helpers import REPO_ROOT

WORKFLOWS = REPO_ROOT / ".github" / "workflows"
SEED = WORKFLOWS / "seed.yml"


@pytest.fixture(scope="module")
def workflow() -> dict[str, Any]:
    loaded = yaml.safe_load(SEED.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _triggers(workflow: dict[Any, Any]) -> dict[str, Any]:
    # YAML 1.1 reads the key `on` as the boolean True
    triggers = workflow.get("on", workflow.get(True))
    assert isinstance(triggers, dict)
    return triggers


def _steps(workflow: dict[str, Any]) -> list[dict[str, Any]]:
    steps = workflow["jobs"]["seed"]["steps"]
    assert isinstance(steps, list)
    return steps


def test_it_runs_only_by_hand(workflow: dict[str, Any]) -> None:
    assert set(_triggers(workflow)) == {"workflow_dispatch"}


def test_the_inputs(workflow: dict[str, Any]) -> None:
    inputs = _triggers(workflow)["workflow_dispatch"]["inputs"]
    assert set(inputs) == {"stage", "accounts", "requests_manifest"}
    assert inputs["stage"]["type"] == "choice"
    assert inputs["stage"]["options"] == ["prod", "dev"]
    assert str(inputs["accounts"]["default"]) == "5"
    assert inputs["requests_manifest"]["default"] == ""


def test_credentials_are_the_access_key_secrets_like_deploy_yml(workflow: dict[str, Any]) -> None:
    assert workflow["permissions"] == {"contents": "read"}
    configure = next(step for step in _steps(workflow) if "configure-aws-credentials" in step.get("uses", ""))
    assert configure["with"]["aws-access-key-id"] == "${{ secrets.AWS_ACCESS_KEY_ID }}"
    assert configure["with"]["aws-secret-access-key"] == "${{ secrets.AWS_SECRET_ACCESS_KEY }}"
    assert configure["with"]["aws-region"] == "ap-southeast-2"
    text = SEED.read_text(encoding="utf-8")
    assert "role-to-assume" not in text and "AWS_DEPLOY_ROLE_ARN" not in text and "id-token" not in text
    deploy = yaml.safe_load((WORKFLOWS / "deploy.yml").read_text(encoding="utf-8"))
    deploy_configure = next(
        step for step in deploy["jobs"]["deploy"]["steps"] if "configure-aws" in step.get("uses", "")
    )
    assert deploy_configure["with"] == configure["with"]
    assert deploy["permissions"] == workflow["permissions"]


def test_a_missing_aws_secret_stops_the_run_first(workflow: dict[str, Any]) -> None:
    steps = _steps(workflow)
    check = next(step for step in steps if step.get("name") == "Check the AWS secrets")
    configure = next(step for step in steps if "configure-aws-credentials" in step.get("uses", ""))
    assert steps.index(check) < steps.index(configure)
    assert check["env"]["AWS_ACCESS_KEY_ID"] == "${{ secrets.AWS_ACCESS_KEY_ID }}"
    assert check["env"]["AWS_SECRET_ACCESS_KEY"] == "${{ secrets.AWS_SECRET_ACCESS_KEY }}"
    assert "${{" not in check["run"] and "exit 1" in check["run"]
    # the message names the secrets, never their values
    assert "echo" in check["run"] and '"$AWS_' not in check["run"].split("echo", 1)[1]


def test_phones_are_a_variable_and_the_password_is_a_secret(workflow: dict[str, Any]) -> None:
    load = next(step for step in _steps(workflow) if step.get("name") == "Load the data")
    assert load["env"]["TRIAL_PHONES"] == "${{ vars.TRIAL_PHONES }}"
    assert load["env"]["TRIAL_ACCOUNT_PASSWORD"] == "${{ secrets.TRIAL_ACCOUNT_PASSWORD }}"
    text = SEED.read_text(encoding="utf-8")
    assert "secrets.TRIAL_PHONES" not in text and "vars.TRIAL_ACCOUNT_PASSWORD" not in text


def test_the_stack_outputs_and_the_summary(workflow: dict[str, Any]) -> None:
    load = next(step for step in _steps(workflow) if step.get("name") == "Load the data")
    script = load["run"]
    assert 'stack="thatkhong-$STAGE"' in script
    assert "MediaBucketName" in script and "CloudFrontUrl" in script
    assert "GITHUB_STEP_SUMMARY" in script
    assert "scripts.seed_demo" in script


def test_a_missing_stack_output_stops_before_the_script_runs(workflow: dict[str, Any]) -> None:
    script = next(step for step in _steps(workflow) if step.get("name") == "Load the data")["run"]
    # the outputs are assigned first: `export X="$(...)"` would hide a failure of the command
    assert not re.search(r"export\s+\w+=\"\$\(output", script)
    assert re.search(r'^\s*media_bucket="\$\(output MediaBucketName\)"', script, re.MULTILINE)
    assert re.search(r'^\s*public_url="\$\(output CloudFrontUrl\)"', script, re.MULTILINE)
    check = script.index('"$value" = "None"')
    assert '-z "$value"' in script
    assert "exit 1" in script[check : check + 300]
    assert 'export MEDIA_BUCKET="$media_bucket"' in script
    assert 'export PUBLIC_BASE_URL="$public_url"' in script
    # the check comes before the summary file is touched and before the script that writes to DynamoDB
    assert check < script.index("GITHUB_STEP_SUMMARY")
    assert check < script.index("scripts.seed_demo")
    assert script.index("set -euo pipefail") < script.index("media_bucket=")


def test_the_summary_has_no_full_phone_number() -> None:
    text = SEED.read_text(encoding="utf-8")
    assert "never a full phone number" in text
    assert "TRIAL_PHONES" in text


def test_the_password_is_never_written_out(workflow: dict[str, Any]) -> None:
    for step in _steps(workflow):
        script = str(step.get("run", ""))
        for line in script.splitlines():
            if re.search(r"\becho\b|\bprintf\b|\bcat\b|\bset -x\b", line):
                assert "TRIAL_ACCOUNT_PASSWORD" not in line, line
                assert "secrets." not in line, line
    # the secret is only ever passed through `env:`, never inside a `run:` text or a command line
    for step in _steps(workflow):
        assert "secrets." not in str(step.get("run", ""))
        assert "xtrace" not in str(step.get("run", ""))


def test_the_inputs_are_checked_before_use(workflow: dict[str, Any]) -> None:
    check = next(step for step in _steps(workflow) if step.get("name") == "Check the inputs")
    assert "inputs." not in check["run"]  # values go through `env:`, not into the shell text
    assert "requests_manifest must be a path inside the repo" in check["run"]


def test_no_expression_of_an_input_sits_in_a_run_script(workflow: dict[str, Any]) -> None:
    for step in _steps(workflow):
        assert "${{" not in str(step.get("run", "")), step.get("name")


def test_actionlint_is_clean_when_it_is_installed() -> None:
    tool = shutil.which("actionlint")
    if tool is None:
        pytest.skip("actionlint is not installed")
    done = subprocess.run([tool, str(SEED)], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
