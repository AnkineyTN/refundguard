"""Offline checks of infra/template.yaml against the code and docs/contracts/infra.md. Nothing touches AWS.

Run from the repo root:  uvx --with pyyaml --with pytest pytest infra/tests
"""

from __future__ import annotations

import fnmatch
import importlib.util
import json
import re
import sys
import tomllib
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "infra" / "template.yaml"
DEPLOY = ROOT / ".github" / "workflows" / "deploy.yml"


def _loader() -> type[yaml.SafeLoader]:
    class Loader(yaml.SafeLoader):
        pass

    def tag(loader: yaml.SafeLoader, suffix: str, node: yaml.Node) -> Any:
        if isinstance(node, yaml.ScalarNode):
            value: Any = loader.construct_scalar(node)
        elif isinstance(node, yaml.SequenceNode):
            value = loader.construct_sequence(node, deep=True)
        else:
            assert isinstance(node, yaml.MappingNode)
            value = loader.construct_mapping(node, deep=True)
        name = "Ref" if suffix == "Ref" else "Condition" if suffix == "Condition" else f"Fn::{suffix}"
        return {name: value}

    Loader.add_multi_constructor("!", tag)
    return Loader


def _load_module(name: str, relative: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses looks the module up by name
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def template() -> dict[str, Any]:
    return yaml.load(TEMPLATE.read_text(encoding="utf-8"), Loader=_loader())


@pytest.fixture(scope="module")
def resources(template: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return template["Resources"]


def _of_type(resources: dict[str, dict[str, Any]], resource_type: str) -> dict[str, dict[str, Any]]:
    return {k: v for k, v in resources.items() if v["Type"] == resource_type}


def _sub_text(value: Any) -> str:
    return value["Fn::Sub"] if isinstance(value, dict) else str(value)


def test_tables_match_tables_py(resources: dict[str, dict[str, Any]]) -> None:
    tables = _load_module("tk_tables", "services/api/app/tables.py")
    found = {
        _sub_text(r["Properties"]["TableName"]): r["Properties"]
        for r in _of_type(resources, "AWS::DynamoDB::Table").values()
    }
    assert len(found) == len(tables.TABLES) == 9
    for spec in tables.TABLES:
        props = found.pop(f"tk-${{Stage}}-{spec.name}")
        assert props["BillingMode"] == "PAY_PER_REQUEST"
        keys = [(k["AttributeName"], k["KeyType"]) for k in props["KeySchema"]]
        expected = [(spec.partition_key, "HASH")] + ([(spec.sort_key, "RANGE")] if spec.sort_key else [])
        assert keys == expected, spec.name
        assert {a["AttributeName"]: a["AttributeType"] for a in props["AttributeDefinitions"]} == {
            name: "S" for name, _ in expected
        }
        ttl = props.get("TimeToLiveSpecification")
        if spec.ttl_attribute is None:
            assert ttl is None, spec.name
        else:
            assert ttl == {"AttributeName": spec.ttl_attribute, "Enabled": True}, spec.name
        assert "GlobalSecondaryIndexes" not in props and "LocalSecondaryIndexes" not in props
    assert not found


def test_buckets_are_private_and_encrypted(resources: dict[str, dict[str, Any]]) -> None:
    buckets = _of_type(resources, "AWS::S3::Bucket")
    assert set(buckets) == {"MediaBucket", "WebBucket"}
    for name, bucket in buckets.items():
        props = bucket["Properties"]
        assert props["PublicAccessBlockConfiguration"] == {
            "BlockPublicAcls": True,
            "BlockPublicPolicy": True,
            "IgnorePublicAcls": True,
            "RestrictPublicBuckets": True,
        }, name
        sse = props["BucketEncryption"]["ServerSideEncryptionConfiguration"][0]
        assert sse["ServerSideEncryptionByDefault"]["SSEAlgorithm"] == "AES256"
    media = buckets["MediaBucket"]["Properties"]
    rule = next(r for r in media["LifecycleConfiguration"]["Rules"] if r.get("Prefix") == "frames/")
    assert rule["ExpirationInDays"] == 7 and rule["Status"] == "Enabled"
    cors_if = media["CorsConfiguration"]["Fn::If"]
    assert cors_if[0] == "HasCors" and cors_if[2] == {"Ref": "AWS::NoValue"}  # prod without a URL: no CORS
    (cors,) = cors_if[1]["CorsRules"]
    assert cors["AllowedMethods"] == ["PUT"] and cors["AllowedHeaders"] == ["Content-Type"]


def test_web_bucket_readable_only_by_cloudfront(resources: dict[str, dict[str, Any]]) -> None:
    statements = resources["WebBucketPolicy"]["Properties"]["PolicyDocument"]["Statement"]
    allows = [s for s in statements if s["Effect"] == "Allow"]
    assert len(allows) == 1
    assert allows[0]["Principal"] == {"Service": "cloudfront.amazonaws.com"}
    assert allows[0]["Action"] == "s3:GetObject"
    assert "AWS:SourceArn" in allows[0]["Condition"]["StringEquals"]
    origins = resources["Distribution"]["Properties"]["DistributionConfig"]["Origins"]
    web_origin = next(o for o in origins if o["Id"] == "web")
    assert "OriginAccessControlId" in web_origin


def _function(resources: dict[str, dict[str, Any]], name: str) -> dict[str, Any]:
    return resources[name]["Properties"]


@pytest.mark.parametrize(
    ("name", "code_uri", "handler", "timeout", "memory"),
    [
        ("ApiFunction", "../services/api/", "app.main.handler", 29, 512),
        ("PipelineFunction", "../services/api/", "app.pipeline.handler", 900, 512),
        ("AiFunction", "../services/ai/", "app.entrypoint.handler", 90, 1024),
    ],
)
def test_function_shape(
    resources: dict[str, dict[str, Any]],
    template: dict[str, Any],
    name: str,
    code_uri: str,
    handler: str,
    timeout: int,
    memory: int,
) -> None:
    props = _function(resources, name)
    assert template["Globals"]["Function"] == {"Runtime": "python3.12", "Architectures": ["arm64"]}
    assert props["CodeUri"] == code_uri
    assert props["Handler"] == handler
    assert props["Timeout"] == timeout
    assert props["MemorySize"] == memory
    assert "Runtime" not in props and "Architectures" not in props  # inherited from Globals


def test_pipeline_does_not_retry(resources: dict[str, dict[str, Any]]) -> None:
    assert _function(resources, "PipelineFunction")["EventInvokeConfig"]["MaximumRetryAttempts"] == 0


def test_api_route_and_default_stage(resources: dict[str, dict[str, Any]]) -> None:
    event = _function(resources, "ApiFunction")["Events"]["Api"]
    assert event["Type"] == "HttpApi"
    assert event["Properties"]["Path"] == "/api/{proxy+}"
    assert event["Properties"]["Method"] == "ANY"
    assert event["Properties"]["PayloadFormatVersion"] == "2.0"
    http_api = resources["HttpApi"].get("Properties", {})
    assert "StageName" not in http_api  # SAM then creates `$default`
    assert "DefaultRouteSettings" not in http_api  # a stage-wide limit would block everyone


def test_environment_variables(resources: dict[str, dict[str, Any]]) -> None:
    config = _load_module("tk_config", "services/api/app/config.py")
    # Optional variables have defaults in code, so the template does not set them (infra.md section 3).
    optional = {
        "COST_EST_CHECK_BEAT_MICROS",
        "COST_EST_ASSESS_STRONG_MICROS",
        "COST_EST_ASSESS_FAST_MICROS",
        "AI_INVOKE_TIMEOUT_S",
        "ASSESS_CONCURRENCY",
        "RATE_IMAGES_PER_SHOP_DAY",
    }
    # Set on ApiFunction only (infra.md section 3): rate limits of API routes, the assistant (B6a3) and the
    # decision email (E2).
    api_only = {
        "RATE_REQUESTS_PER_IP_DAY",
        "RATE_SESSIONS_PER_SHOP_DAY",
        "RATE_ASSISTANT_PER_SHOP_DAY",
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_SENDER_PARAM",
        "SMTP_PASSWORD_PARAM",
        "EMAIL_SENDING_ENABLED",
        "RATE_EMAILS_PER_SHOP_DAY",
        "RATE_EMAILS_PER_RECIPIENT_DAY",
    }
    api_expected = set(config.ENV_VARS) - optional
    shared = api_expected - {"APP_VERSION"} - api_only
    api_env = set(_function(resources, "ApiFunction")["Environment"]["Variables"])
    pipeline_env = set(_function(resources, "PipelineFunction")["Environment"]["Variables"])
    assert api_env == api_expected
    assert pipeline_env == shared
    ai_env = _function(resources, "AiFunction")["Environment"]["Variables"]
    assert ai_env["LLM_PROVIDER"] == "anthropic"
    assert ai_env["LLM_FAST_MODEL"] == "claude-haiku-5-5"
    assert ai_env["LLM_STRONG_MODEL"] == "claude-sonnet-5-5"
    assert {"ANTHROPIC_KEY_PARAM", "MEDIA_BUCKET", "HIGH_VALUE_ORDER_VND"} <= set(ai_env)
    api_vars = _function(resources, "ApiFunction")["Environment"]["Variables"]
    assert "origin-verify-secret" in _sub_text(api_vars["ORIGIN_VERIFY_SECRET"])
    assert "{{resolve:ssm:" in _sub_text(api_vars["ORIGIN_VERIFY_SECRET"])


def _statements(resources: dict[str, dict[str, Any]], name: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for policy in _function(resources, name)["Policies"]:
        if "Fn::If" in policy:
            policy = policy["Fn::If"][1]
        if "Statement" in policy:
            out.extend(policy["Statement"])
    return out


def _actions(statements: list[dict[str, Any]]) -> set[str]:
    actions: set[str] = set()
    for s in statements:
        raw = s["Action"]
        actions.update([raw] if isinstance(raw, str) else raw)
    return actions


def _resource_strings(statement: dict[str, Any]) -> list[str]:
    raw = statement["Resource"]
    items = [raw] if not isinstance(raw, list) else raw
    out: list[str] = []
    for item in items:
        out.append(_sub_text(item) if isinstance(item, dict) and "Fn::Sub" in item else repr(item))
    return out


@pytest.mark.parametrize("name", ["ApiFunction", "PipelineFunction", "AiFunction"])
def test_iam_has_no_wildcards(resources: dict[str, dict[str, Any]], name: str) -> None:
    statements = _statements(resources, name)
    assert statements
    for s in statements:
        assert s["Effect"] == "Allow"
        raw = s["Action"]
        for action in [raw] if isinstance(raw, str) else raw:
            assert "*" not in action, (name, action)
        for resource in _resource_strings(s):
            assert resource != "*", (name, s)
            assert not resource.endswith(":*"), (name, resource)


def test_iam_matches_infra_md(resources: dict[str, dict[str, Any]]) -> None:
    api = _statements(resources, "ApiFunction")
    pipeline = _statements(resources, "PipelineFunction")
    ai = _statements(resources, "AiFunction")

    api_actions = _actions(api)
    dynamodb = {"dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem", "dynamodb:Query"}
    assert dynamodb <= api_actions
    assert {"s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:ListBucket"} <= api_actions
    assert {"lambda:InvokeFunction", "ssm:GetParameter", "bedrock-agentcore:InvokeAgentRuntime"} <= api_actions
    invoke = next(s for s in api if s["Action"] == "lambda:InvokeFunction")
    assert [r.rsplit(":", 1)[1] for r in _resource_strings(invoke)] == ["tk-${Stage}-ai", "tk-${Stage}-pipeline"]
    for s in api + pipeline:
        if s["Action"] == "dynamodb:GetItem" or "dynamodb:GetItem" in s["Action"]:
            assert _resource_strings(s)[0].endswith(":table/tk-${Stage}-*")

    # Pipeline: same as the API function, without the right to call itself.
    invoke_p = next(s for s in pipeline if s["Action"] == "lambda:InvokeFunction")
    assert [r.rsplit(":", 1)[1] for r in _resource_strings(invoke_p)] == ["tk-${Stage}-ai"]
    assert _actions(pipeline) == api_actions

    # AI: read frames/ and references/ and one SSM parameter, nothing else.
    assert _actions(ai) == {"s3:GetObject", "ssm:GetParameter"}
    get_object = next(s for s in ai if s["Action"] == "s3:GetObject")
    assert [r.split("}", 1)[1] for r in _resource_strings(get_object)] == ["/frames/*", "/references/*"]
    ssm = next(s for s in ai if s["Action"] == "ssm:GetParameter")
    assert _resource_strings(ssm)[0].endswith("parameter/thatkhong/${Stage}/anthropic-api-key")


def test_cloudfront(resources: dict[str, dict[str, Any]]) -> None:
    config = resources["Distribution"]["Properties"]["DistributionConfig"]
    default = config["DefaultCacheBehavior"]
    assert default["ViewerProtocolPolicy"] == "redirect-to-https"
    assert default["CachePolicyId"].startswith("658327ea")  # CachingOptimized
    assert default["FunctionAssociations"][0]["EventType"] == "viewer-request"
    (api,) = config["CacheBehaviors"]
    assert api["PathPattern"] == "/api/*"
    assert api["CachePolicyId"].startswith("4135ea2d")  # CachingDisabled
    assert set(api["AllowedMethods"]) == {"GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"}
    api_origin = next(o for o in config["Origins"] if o["Id"] == "api")
    assert api_origin["CustomOriginConfig"]["OriginProtocolPolicy"] == "https-only"
    header = api_origin["OriginCustomHeaders"][0]
    assert header["HeaderName"] == "X-Origin-Verify"
    assert "{{resolve:ssm:/thatkhong/${Stage}/origin-verify-secret}}" in _sub_text(header["HeaderValue"])

    # Managed-AllViewerExceptHostHeader: all headers but Host, all cookies, all query strings, viewer headers.
    assert api["OriginRequestPolicyId"] == "b689b0a8-53d0-40ab-baf2-68738e2966ac"
    assert "ApiOriginRequestPolicy" not in resources

    security = resources["SecurityHeadersPolicy"]["Properties"]["ResponseHeadersPolicyConfig"]
    assert "StrictTransportSecurity" in security["SecurityHeadersConfig"]
    assert security["SecurityHeadersConfig"]["ContentTypeOptions"]["Override"] is True
    assert security["SecurityHeadersConfig"]["ReferrerPolicy"]["ReferrerPolicy"] == "strict-origin-when-cross-origin"
    assert security["CustomHeadersConfig"]["Items"][0]["Value"] == "camera=(self)"


def test_outputs(template: dict[str, Any]) -> None:
    assert {
        "CloudFrontDomain",
        "HttpApiUrl",
        "MediaBucketName",
        "WebBucketName",
        "ApiFunctionName",
        "PipelineFunctionName",
        "AiFunctionName",
    } <= set(template["Outputs"])


def test_no_circular_public_url(resources: dict[str, dict[str, Any]]) -> None:
    """The functions and the media bucket take PublicBaseUrl as a parameter, never the Distribution."""
    for name in ("ApiFunction", "PipelineFunction", "MediaBucket"):
        assert "Distribution" not in repr(resources[name])


SECRET_PATTERNS = [
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"sk-ant-[A-Za-z0-9_-]{10,}"),
    re.compile(r"arn:aws:[a-z0-9-]+:[a-z0-9-]*:\d{12}:"),
    re.compile(r"(?<![\w$])\d{12}(?!\w)"),
]


@pytest.mark.parametrize("path", [TEMPLATE, ROOT / "infra" / "samconfig.toml", ROOT / "infra" / "README.md", DEPLOY])
def test_no_secrets_or_account_ids(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    for pattern in SECRET_PATTERNS:
        assert not pattern.search(text), (path.name, pattern.pattern)


def test_deploy_workflow_is_manual_and_uses_access_key_secrets() -> None:
    workflow = yaml.safe_load(DEPLOY.read_text(encoding="utf-8"))
    triggers = workflow.get(True, workflow.get("on"))  # PyYAML reads the key `on` as True
    assert set(triggers) == {"workflow_dispatch"}
    assert workflow["permissions"] == {"contents": "read"}
    text = DEPLOY.read_text(encoding="utf-8")
    configure = next(
        step for step in workflow["jobs"]["deploy"]["steps"] if "configure-aws-credentials" in step.get("uses", "")
    )
    assert configure["uses"] == "aws-actions/configure-aws-credentials@v4"
    assert configure["with"]["aws-access-key-id"] == "${{ secrets.AWS_ACCESS_KEY_ID }}"
    assert configure["with"]["aws-secret-access-key"] == "${{ secrets.AWS_SECRET_ACCESS_KEY }}"
    assert configure["with"]["aws-region"] == "ap-southeast-2"
    assert configure["with"]["mask-aws-account-id"] is True
    assert "role-to-assume" not in text and "AWS_DEPLOY_ROLE_ARN" not in text and "id-token" not in text
    # a first step stops early when a secret is empty; the secrets go through `env:`, never inside `run:`
    steps = workflow["jobs"]["deploy"]["steps"]
    check = next(step for step in steps if step.get("name") == "Check the AWS secrets")
    assert steps.index(check) < steps.index(configure)
    assert check["env"]["AWS_ACCESS_KEY_ID"] == "${{ secrets.AWS_ACCESS_KEY_ID }}"
    assert check["env"]["AWS_SECRET_ACCESS_KEY"] == "${{ secrets.AWS_SECRET_ACCESS_KEY }}"
    assert "${{" not in check["run"] and "exit 1" in check["run"]
    assert all("secrets." not in str(step.get("run", "")) for step in steps)
    assert "sam build --use-container" in text
    assert "sam deploy" in text and "--config-file infra/samconfig.toml" in text
    # SAM CLI rejects empty values: optional parameters are passed only when the input is filled in.
    for key in ("PublicBaseUrl", "AiAgentRuntimeArn"):
        lines = [line.strip() for line in text.splitlines() if f"{key}=" in line]
        assert lines, key
        assert all(line.startswith("if [ -n ") for line in lines), (key, lines)


def test_template_has_no_waf_and_no_lambda_at_edge(resources: dict[str, dict[str, Any]]) -> None:
    """Neither service is in the Free Tier of this account type (infra.md section 1)."""
    assert not [name for name, resource in resources.items() if str(resource["Type"]).startswith("AWS::WAFv2::")]
    assert not [name for name, resource in resources.items() if str(resource["Type"]).startswith("AWS::WAF::")]
    text = TEMPLATE.read_text(encoding="utf-8")
    assert "WebACLId" not in text
    assert "LambdaFunctionAssociations" not in text


def test_samconfig_region_is_sydney_in_every_environment() -> None:
    config = tomllib.loads((ROOT / "infra" / "samconfig.toml").read_text(encoding="utf-8"))
    assert {"default", "dev", "prod"} <= set(config)
    for env, sections in config.items():
        if env == "version":
            continue
        assert sections["global"]["parameters"]["region"] == "ap-southeast-2", env


def _deploy_steps() -> list[dict[str, Any]]:
    workflow = yaml.safe_load(DEPLOY.read_text(encoding="utf-8"))
    return workflow["jobs"]["deploy"]["steps"]


def _step_index(steps: list[dict[str, Any]], needle: str) -> int:
    for i, step in enumerate(steps):
        if needle in str(step.get("run", "")) or needle in str(step.get("uses", "")):
            return i
    raise AssertionError(f"no step contains {needle!r}")


def test_deploy_web_input_defaults_to_true() -> None:
    workflow = yaml.safe_load(DEPLOY.read_text(encoding="utf-8"))
    inputs = (workflow.get("on") or workflow[True])["workflow_dispatch"]["inputs"]
    assert inputs["deploy_web"]["type"] == "boolean" and inputs["deploy_web"]["default"] is True
    assert {"stage", "public_base_url", "ai_runtime", "ai_agent_runtime_arn"} <= set(inputs)


def test_web_steps_are_guarded_and_after_deploy() -> None:
    steps = _deploy_steps()
    deploy = _step_index(steps, "sam deploy")
    web = steps[_step_index(steps, "pnpm/action-setup") : _step_index(steps, "create-invalidation") + 1]
    assert len(web) >= 7
    for step in web:
        condition = step.get("if", "")
        assert "inputs.deploy_web" in condition and "hashFiles('apps/web/package.json') != ''" in condition
    assert steps.index(web[0]) > deploy


def test_web_build_is_real_and_bundle_check_precedes_sync() -> None:
    steps = _deploy_steps()
    text = DEPLOY.read_text(encoding="utf-8")
    assert "build:mock" not in text
    assert any(step.get("run") == "pnpm --filter web --fail-if-no-match build" for step in steps)
    assert _step_index(steps, "check:bundle") < _step_index(steps, "aws s3 sync")
    assert _step_index(steps, "--fail-if-no-match build") < _step_index(steps, "check:bundle")
    assert _step_index(steps, "aws s3 sync") < _step_index(steps, "create-invalidation")
    node = steps[_step_index(steps, "actions/setup-node")]
    assert node["with"]["node-version-file"] == ".nvmrc" and node["with"]["cache"] == "pnpm"


def test_web_targets_come_from_stack_outputs_and_cache_headers_are_set() -> None:
    steps = _deploy_steps()
    text = DEPLOY.read_text(encoding="utf-8")
    assert 'describe-stacks --stack-name "$STACK_NAME"' in text
    assert "thatkhong-${{ inputs.stage }}" in text
    for key in ("WebBucketName", "DistributionId"):
        assert key in text
    sync = steps[_step_index(steps, "aws s3 sync")]["run"]
    cmds = [c for c in re.split(r"\n(?=\s*aws s3 sync)", sync) if "aws s3 sync" in c]
    assert len(cmds) == 3
    assets, rest, cleanup = cmds
    # Order: assets first, then everything else, then the --delete cleanup last.
    assert "apps/web/dist/assets" in assets and "immutable" in assets and "--delete" not in assets
    assert "--exclude" in rest and "no-cache" in rest and "--delete" not in rest and "immutable" not in rest
    assert "--delete" in cleanup and "--cache-control" not in cleanup
    assert all("--only-show-errors" in c for c in cmds)
    assert "dist/index.html" in sync
    invalidate = steps[_step_index(steps, "create-invalidation")]["run"]
    assert "--query Invalidation.Id --output text" in invalidate
    creds = steps[_step_index(steps, "configure-aws-credentials")]
    assert creds["with"]["mask-aws-account-id"] is True
    for step in steps:
        if "--filter web" in step.get("run", ""):
            assert "--fail-if-no-match" in step["run"]
    assert not re.search(r"arn:aws|\b\d{12}\b|AKIA[0-9A-Z]{12}", text)
    assert not re.search(r"s3://(?!\$)", text)


def test_deploy_files_have_no_bom_and_readme_keeps_vietnamese_title() -> None:
    root = Path(__file__).resolve().parents[2]
    for rel in (".github/workflows/deploy.yml", "infra/README.md"):
        assert not (root / rel).read_bytes().startswith(b"\xef\xbb\xbf"), rel
    assert "Thật Không?" in (root / "infra/README.md").read_text(encoding="utf-8")


def test_upload_step_rejects_empty_bucket_name() -> None:
    steps = _deploy_steps()
    sync = steps[_step_index(steps, "aws s3 sync")]["run"]
    assert sync.index('[ -n "$WEB_BUCKET" ]') < sync.index("aws s3 sync")


def test_summary_prints_cloudfront_url_and_is_not_web_gated() -> None:
    steps = _deploy_steps()
    summary = steps[_step_index(steps, "GITHUB_STEP_SUMMARY")]
    assert "CloudFrontUrl" in summary["run"] and "public_base_url" in summary["run"]
    assert "deploy_web" not in summary.get("if", "")


def test_readme_lists_extra_deploy_role_permissions() -> None:
    readme = (ROOT / "infra" / "README.md").read_text(encoding="utf-8")
    for needle in (
        "cloudformation:DescribeStacks",
        "s3:ListBucket",
        "s3:PutObject",
        "s3:DeleteObject",
        "cloudfront:CreateInvalidation",
        "deploy_web",
    ):
        assert needle in readme


# ---------------------------------------------------------------- infra/iam/deploy-user-policy.json
POLICY = ROOT / "infra" / "iam" / "deploy-user-policy.json"

# Service prefixes the deploy user needs for each resource type of the template (SAM expands Serverless::* into the rest).
TYPE_TO_PREFIXES = {
    "AWS::DynamoDB::Table": {"dynamodb"},
    "AWS::S3::Bucket": {"s3"},
    "AWS::S3::BucketPolicy": {"s3"},
    "AWS::CloudFront::Distribution": {"cloudfront"},
    "AWS::CloudFront::Function": {"cloudfront"},
    "AWS::CloudFront::OriginAccessControl": {"cloudfront"},
    "AWS::CloudFront::ResponseHeadersPolicy": {"cloudfront"},
    "AWS::Serverless::Function": {"lambda", "iam"},
    "AWS::Serverless::HttpApi": {"apigateway"},
}


def _policy() -> dict[str, Any]:
    return json.loads(POLICY.read_text(encoding="utf-8"))


def _policy_statements() -> list[dict[str, Any]]:
    return _policy()["Statement"]


def _as_list(value: Any) -> list[str]:
    return [value] if isinstance(value, str) else list(value)


def test_policy_file_is_clean_json() -> None:
    raw = POLICY.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
    text = raw.decode("utf-8")
    policy = json.loads(text)
    assert policy["Version"] == "2012-10-17"
    assert re.search(r"\d{12}", text) is None  # no real account id, only the placeholder
    assert "ACCOUNT_ID" in text
    assert not any(pattern.search(text) for pattern in SECRET_PATTERNS)
    assert all(statement["Effect"] == "Allow" and statement.get("Sid") for statement in policy["Statement"])


def _concrete_policy_text() -> str:
    return POLICY.read_text(encoding="utf-8").replace("ACCOUNT_ID", "0" * 12)


def test_policy_fits_a_managed_policy() -> None:
    """A customer managed policy is limited to 6,144 characters without whitespace (an inline user policy to 2,048)."""
    assert len(re.sub(r"\s", "", _concrete_policy_text())) <= 6144


def test_policy_covers_every_resource_type_of_the_template(resources: dict[str, dict[str, Any]]) -> None:
    prefixes = {action.split(":")[0] for statement in _policy_statements() for action in _as_list(statement["Action"])}
    types = {resource["Type"] for resource in resources.values()}
    assert types <= set(TYPE_TO_PREFIXES), types - set(TYPE_TO_PREFIXES)  # a new type needs a row in the table
    for resource_type in types:
        assert TYPE_TO_PREFIXES[resource_type] <= prefixes, resource_type
    assert {"cloudformation", "ssm", "logs"} <= prefixes


def test_policy_allows_the_actions_the_workflows_need() -> None:
    patterns = [action for statement in _policy_statements() for action in _as_list(statement["Action"])]
    needed = [
        "cloudformation:DescribeStacks",
        "cloudformation:CreateChangeSet",
        "cloudfront:CreateFunction",
        "cloudfront:CreateDistributionWithTags",
        "cloudfront:CreateInvalidation",
        "dynamodb:UpdateTimeToLive",
        "dynamodb:TransactWriteItems",
        "lambda:PutFunctionEventInvokeConfig",  # PipelineFunction sets EventInvokeConfig
        "lambda:AddPermission",
        "iam:PassRole",
        "iam:UpdateRole",
        "s3:PutBucketPolicy",
        "s3:PutBucketOwnershipControls",
        "s3:PutObject",
        "ssm:GetParameters",
    ]
    for action in needed:
        assert any(fnmatch.fnmatchcase(action, pattern) for pattern in patterns), action


def test_policy_allows_the_sam_managed_stack_and_the_serverless_transform() -> None:
    by_sid = {statement["Sid"]: statement for statement in _policy_statements()}
    stacks = _as_list(by_sid["CloudFormationStacks"]["Resource"])
    assert any(":stack/aws-sam-cli-managed-default/" in arn for arn in stacks)
    assert any(":stack/thatkhong-*/" in arn for arn in stacks)
    transform = _as_list(by_sid["CloudFormationSamTransform"]["Resource"])
    assert transform == ["arn:aws:cloudformation:ap-southeast-2:aws:transform/Serverless-2016-10-31"]
    assert "samclisourcebucket-*" in " ".join(_as_list(by_sid["S3Buckets"]["Resource"]))
    assert "resolve_s3 = true" in (ROOT / "infra" / "samconfig.toml").read_text(encoding="utf-8")


def _name(value: Any, stage: str) -> str:
    text = value["Fn::Sub"] if isinstance(value, dict) else value
    return text.replace("${Stage}", stage).replace("${AWS::AccountId}", "0" * 12)


@pytest.mark.parametrize("stage", ["prod", "dev"])
def test_every_resource_name_of_the_template_matches_a_policy_arn(
    resources: dict[str, dict[str, Any]], stage: str
) -> None:
    region, account = "ap-southeast-2", "0" * 12
    concrete = json.loads(_concrete_policy_text())
    arns = [arn for statement in concrete["Statement"] for arn in _as_list(statement["Resource"])]
    expected: list[str] = []
    for logical, resource in resources.items():
        props = resource.get("Properties", {})
        kind = resource["Type"]
        if kind == "AWS::S3::Bucket":
            name = _name(props["BucketName"], stage)
            expected += [f"arn:aws:s3:::{name}", f"arn:aws:s3:::{name}/frames/x.jpg"]
        elif kind == "AWS::DynamoDB::Table":
            name = _name(props["TableName"], stage)
            expected += [f"arn:aws:dynamodb:{region}:{account}:table/{name}"]
        elif kind == "AWS::Serverless::Function":
            name = _name(props["FunctionName"], stage)
            expected += [
                f"arn:aws:lambda:{region}:{account}:function:{name}",
                f"arn:aws:logs:{region}:{account}:log-group:/aws/lambda/{name}",
                f"arn:aws:logs:{region}:{account}:log-group:/aws/lambda/{name}:log-stream:x",
                # SAM names the role <stack>-<LogicalId>Role-<suffix>
                f"arn:aws:iam::{account}:role/thatkhong-{stage}-{logical}Role-ABC123",
            ]
    expected += [
        f"arn:aws:cloudformation:{region}:{account}:stack/thatkhong-{stage}/0b4f1c2e",
        f"arn:aws:apigateway:{region}::/apis/abc123",
        f"arn:aws:ssm:{region}:{account}:parameter/thatkhong/{stage}/session-signing-key",
    ]
    assert len(expected) >= 9 + 2 + 3 * 4
    for arn in expected:
        assert any(fnmatch.fnmatchcase(arn, pattern) for pattern in arns), arn


def test_policy_wildcards_are_limited_to_the_stack_resources() -> None:
    wildcard_services = {"cloudformation", "s3", "lambda", "dynamodb", "apigateway", "cloudfront", "logs"}
    for statement in _policy_statements():
        actions = _as_list(statement["Action"])
        resources = _as_list(statement["Resource"])
        assert "*" not in actions and "iam:*" not in actions and "ssm:*" not in actions, statement["Sid"]
        for action in actions:
            service = action.split(":")[0]
            if action.endswith("*"):
                assert service in wildcard_services, action
            if service == "iam":
                assert not action.endswith("*"), action
        if "*" in resources:
            # only CloudFront (no ARN can be written before create) and two CloudFormation actions without resource scope
            assert statement["Sid"] in {"CloudFront", "CloudFormationNoResourceScope"}, statement["Sid"]
            assert {a.split(":")[0] for a in actions} <= {"cloudfront", "cloudformation"}
        else:
            for arn in resources:
                assert arn.startswith("arn:aws:"), arn
                assert not arn.endswith(":*") or "log-group" in arn, arn
        for arn in resources:
            if ":iam::" in arn and ":role/" in arn:
                assert arn.endswith(":role/thatkhong-*"), arn
            if ":ssm:" in arn:
                assert arn.endswith(":parameter/thatkhong/*"), arn
            if ":dynamodb:" in arn:
                assert ":table/tk-*" in arn, arn
            if ":lambda:" in arn:
                assert arn.endswith(":function:tk-*"), arn
            if ":s3:::" in arn:
                assert arn.startswith(("arn:aws:s3:::tk-*-", "arn:aws:s3:::aws-sam-cli-managed-default-")), arn


# ---------------------------------------------------------------- cost and rate parameters (A6b1)
LIMIT_PARAMETERS = {
    "DailyCostSoftUsd": ("0.9", "DAILY_COST_SOFT_USD", "daily_cost_soft_usd", ("ApiFunction", "PipelineFunction")),
    "DailyCostHardUsd": ("1.2", "DAILY_COST_HARD_USD", "daily_cost_hard_usd", ("ApiFunction", "PipelineFunction")),
    "RateRequestsPerIpDay": ("20", "RATE_REQUESTS_PER_IP_DAY", "rate_requests_per_ip_day", ("ApiFunction",)),
    "RateSessionsPerShopDay": ("40", "RATE_SESSIONS_PER_SHOP_DAY", "rate_sessions_per_shop_day", ("ApiFunction",)),
}


def test_limit_parameters_have_the_right_defaults(template: dict[str, Any]) -> None:
    for name, (default, _env, _input, _functions) in LIMIT_PARAMETERS.items():
        parameter = template["Parameters"][name]
        assert parameter["Type"] == "String" and parameter["Default"] == default, name
        pattern = re.compile(parameter["AllowedPattern"])
        assert pattern.fullmatch(default), name
        assert not pattern.fullmatch("abc") and not pattern.fullmatch("") and not pattern.fullmatch("-1"), name
    assert not re.compile(template["Parameters"]["RateRequestsPerIpDay"]["AllowedPattern"]).fullmatch("0")


def test_limit_environment_variables_reference_the_parameters(resources: dict[str, dict[str, Any]]) -> None:
    for name, (_default, env, _input, functions) in LIMIT_PARAMETERS.items():
        for function in functions:
            assert _function(resources, function)["Environment"]["Variables"][env] == {"Ref": name}, (function, env)
    pipeline_env = _function(resources, "PipelineFunction")["Environment"]["Variables"]
    assert "RATE_REQUESTS_PER_IP_DAY" not in pipeline_env and "RATE_SESSIONS_PER_SHOP_DAY" not in pipeline_env


def test_deploy_workflow_takes_and_passes_the_four_limits() -> None:
    workflow = yaml.safe_load(DEPLOY.read_text(encoding="utf-8"))
    triggers = workflow.get(True, workflow.get("on"))
    inputs = triggers["workflow_dispatch"]["inputs"]
    steps = _deploy_steps()
    deploy = steps[_step_index(steps, "sam deploy")]
    for name, (default, env, input_name, _functions) in LIMIT_PARAMETERS.items():
        assert inputs[input_name]["type"] == "string" and inputs[input_name]["default"] == default, input_name
        assert "04/12" in inputs[input_name]["description"], input_name
        assert deploy["env"][env] == "${{ inputs." + input_name + " }}", env
        assert f'"{name}=${env}"' in deploy["run"], name
    assert "${{" not in deploy["run"]


def test_limits_are_checked_before_the_build_and_never_inlined() -> None:
    steps = _deploy_steps()
    check = steps[_step_index(steps, "must be at most 10")]
    assert steps.index(check) < _step_index(steps, "sam build")
    assert "${{" not in check["run"] and "exit 1" in check["run"]
    for _default, env, input_name, _functions in LIMIT_PARAMETERS.values():
        assert check["env"][env] == "${{ inputs." + input_name + " }}"
    summary = steps[_step_index(steps, "GITHUB_STEP_SUMMARY")]
    assert "${{" not in summary["run"]
    for _default, env, _input, _functions in LIMIT_PARAMETERS.values():
        assert f"${{{env}}}" in summary["run"], env


def test_limits_are_documented_with_the_reminder() -> None:
    for rel in ("infra/README.md", "docs/contracts/infra.md"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        for name, (default, _env, _input, _functions) in LIMIT_PARAMETERS.items():
            assert name in text and default in text, (rel, name)
        assert "04/12" in text, rel


def test_gitignore_ignores_eval_data_but_not_eval_results() -> None:
    lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "eval/data/" in lines
    assert not any(line.strip().startswith("eval/results") for line in lines)
