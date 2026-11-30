"""`.github/workflows/seed.yml`: manual run, OIDC like deploy.yml, inputs, and no secret in the output."""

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


def test_the_role_comes_from_oidc_like_deploy_yml(workflow: dict[str, Any]) -> None:
    assert workflow["permissions"]["id-token"] == "write"
    assert workflow["permissions"]["contents"] == "read"
    configure = next(step for step in _steps(workflow) if "configure-aws-credentials" in step.get("uses", ""))
    assert configure["with"]["role-to-assume"] == "${{ vars.AWS_DEPLOY_ROLE_ARN }}"
    assert configure["with"]["aws-region"] == "ap-southeast-1"
    deploy = yaml.safe_load((WORKFLOWS / "deploy.yml").read_text(encoding="utf-8"))
    deploy_configure = next(
        step for step in deploy["jobs"]["deploy"]["steps"] if "configure-aws" in step.get("uses", "")
    )
    assert deploy_configure["with"]["role-to-assume"] == configure["with"]["role-to-assume"]
    assert "AWS_ACCESS_KEY_ID" not in SEED.read_text(encoding="utf-8")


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
