""".github/workflows/export-eval.yml (A6b2): manual run, inputs through `env:`, the secrets of deploy.yml, a 3-day artifact."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]

REPO_ROOT = Path(__file__).resolve().parents[4]
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
EXPORT = WORKFLOWS / "export-eval.yml"


@pytest.fixture(scope="module")
def workflow() -> dict[str, Any]:
    loaded = yaml.safe_load(EXPORT.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def steps_of(workflow: dict[str, Any]) -> list[dict[str, Any]]:
    steps = workflow["jobs"]["export"]["steps"]
    assert isinstance(steps, list)
    return steps


def step_named(workflow: dict[str, Any], name: str) -> dict[str, Any]:
    return next(step for step in steps_of(workflow) if step.get("name") == name)


def test_it_runs_only_by_hand_and_only_reads(workflow: dict[Any, Any]) -> None:
    triggers = workflow.get("on", workflow.get(True))  # YAML 1.1 reads the key `on` as the boolean True
    assert isinstance(triggers, dict) and set(triggers) == {"workflow_dispatch"}
    assert workflow["permissions"] == {"contents": "read"}


def test_the_inputs(workflow: dict[Any, Any]) -> None:
    triggers: Any = workflow.get("on", workflow.get(True))
    inputs = triggers["workflow_dispatch"]["inputs"]
    assert set(inputs) == {"stage", "shop_id", "from_date", "to_date"}
    assert inputs["stage"]["type"] == "choice" and inputs["stage"]["options"] == ["prod", "dev"]
    for name in ("shop_id", "from_date", "to_date"):
        assert inputs[name]["required"] is True


def test_the_credentials_are_the_access_key_secrets_of_deploy_yml(workflow: dict[str, Any]) -> None:
    configure = next(step for step in steps_of(workflow) if "configure-aws-credentials" in step.get("uses", ""))
    assert configure["with"]["aws-region"] == "ap-southeast-2"
    assert configure["with"]["mask-aws-account-id"] is True
    deploy = yaml.safe_load((WORKFLOWS / "deploy.yml").read_text(encoding="utf-8"))
    deploy_configure = next(
        step for step in deploy["jobs"]["deploy"]["steps"] if "configure-aws" in step.get("uses", "")
    )
    assert configure["with"]["aws-access-key-id"] == deploy_configure["with"]["aws-access-key-id"]
    assert configure["with"]["aws-secret-access-key"] == deploy_configure["with"]["aws-secret-access-key"]
    text = EXPORT.read_text(encoding="utf-8")
    assert "role-to-assume" not in text and "id-token" not in text


def test_a_missing_aws_secret_stops_the_run_before_any_call(workflow: dict[str, Any]) -> None:
    steps = steps_of(workflow)
    check = step_named(workflow, "Check the AWS secrets")
    configure = next(step for step in steps if "configure-aws-credentials" in step.get("uses", ""))
    assert steps.index(check) < steps.index(configure)
    assert check["env"]["AWS_ACCESS_KEY_ID"] == "${{ secrets.AWS_ACCESS_KEY_ID }}"
    assert check["env"]["AWS_SECRET_ACCESS_KEY"] == "${{ secrets.AWS_SECRET_ACCESS_KEY }}"
    assert "-z " in check["run"] and "exit 1" in check["run"] and "${{" not in check["run"]


def test_no_expression_sits_in_a_script_and_the_secrets_are_only_in_env_or_with(workflow: dict[str, Any]) -> None:
    for step in steps_of(workflow):
        script = str(step.get("run", ""))
        assert "${{" not in script, step.get("name")  # every value reaches a script through `env:`
        assert "secrets." not in script
        assert "xtrace" not in script and "set -x" not in script
    export = step_named(workflow, "Export the data")
    assert export["env"]["STAGE"] == "${{ inputs.stage }}"
    assert export["env"]["SHOP_ID"] == "${{ inputs.shop_id }}"
    assert export["env"]["FROM_DATE"] == "${{ inputs.from_date }}"
    assert export["env"]["TO_DATE"] == "${{ inputs.to_date }}"
    check = step_named(workflow, "Check the inputs")
    assert {check["env"][name] for name in ("SHOP_ID", "FROM_DATE", "TO_DATE")} == {
        "${{ inputs.shop_id }}",
        "${{ inputs.from_date }}",
        "${{ inputs.to_date }}",
    }


def test_the_inputs_are_checked_before_the_export_reads_anything(workflow: dict[str, Any]) -> None:
    steps = steps_of(workflow)
    check = step_named(workflow, "Check the inputs")
    assert steps.index(check) < steps.index(step_named(workflow, "Export the data"))
    script = check["run"]
    assert "[a-hjkmnp-z2-9]{8}" in script  # the shop id alphabet of data.md
    assert "[0-9]{4}-[0-9]{2}-[0-9]{2}" in script
    assert script.count("exit 1") >= 3


def test_the_bucket_comes_from_the_stack_and_a_missing_output_stops_the_run(workflow: dict[str, Any]) -> None:
    script = step_named(workflow, "Export the data")["run"]
    assert 'stack="thatkhong-$STAGE"' in script and "describe-stacks" in script
    assert re.search(r'^\s*media_bucket="\$\(output MediaBucketName\)"', script, re.MULTILINE)
    assert not re.search(r"export\s+\w+=\"\$\(output", script)  # `export X="$(...)"` would hide a failure
    stop = script.index('"$media_bucket" = "None"')
    assert stop < script.index("export_eval.py")
    assert 'export MEDIA_BUCKET="$media_bucket"' in script
    assert 'export TABLE_PREFIX="tk-$STAGE-"' in script  # the tables have no output: the template names them by stage
    assert script.index("set -euo pipefail") < script.index("media_bucket=")


def test_the_script_runs_in_services_api_with_the_four_inputs(workflow: dict[str, Any]) -> None:
    export = step_named(workflow, "Export the data")
    assert export["working-directory"] == "services/api"
    script = re.sub(r"\\\n\s*", " ", export["run"])
    assert 'uv run python scripts/export_eval.py --stage "$STAGE" --shop-id "$SHOP_ID"' in script
    assert '--from "$FROM_DATE" --to "$TO_DATE" --out "$out"' in script
    assert (REPO_ROOT / "services" / "api" / "scripts" / "export_eval.py").is_file()


def test_the_summary_has_counts_only(workflow: dict[str, Any]) -> None:
    script = step_named(workflow, "Export the data")["run"]
    assert "GITHUB_STEP_SUMMARY" in script and "summary.txt" in script
    assert "cases.jsonl" not in script and "timing.csv" not in script  # the content of the export is never printed
    assert not re.search(r"\b(cat|head|tail)\b[^\n]*(jsonl|csv)", script)


def test_the_artifact_is_named_by_shop_and_days_and_kept_1_day(workflow: dict[str, Any]) -> None:
    upload = next(step for step in steps_of(workflow) if "upload-artifact" in step.get("uses", ""))
    assert upload["with"]["retention-days"] == 1  # the repo is public since 03/12
    assert upload["with"]["name"] == "${{ steps.inputs.outputs.artifact }}"
    assert upload["with"]["path"] == "${{ env.EXPORT_DIR }}"
    check = step_named(workflow, "Check the inputs")
    assert check["id"] == "inputs"
    assert 'artifact=eval-export-$SHOP_ID-$FROM_DATE-$TO_DATE" >> "$GITHUB_OUTPUT"' in check["run"]
    export = step_named(workflow, "Export the data")
    assert 'echo "EXPORT_DIR=$out" >> "$GITHUB_ENV"' in export["run"]
    assert steps_of(workflow).index(export) < steps_of(workflow).index(upload)


def test_the_file_is_utf8_without_bom_and_lf() -> None:
    raw = EXPORT.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
    raw.decode("utf-8")


@pytest.mark.skipif(shutil.which("actionlint") is None, reason="actionlint is not installed")
def test_actionlint_is_clean() -> None:
    result = subprocess.run(["actionlint", str(EXPORT)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
