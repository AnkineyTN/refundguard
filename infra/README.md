# infra/

AWS SAM template for Thật Không?. Spec: `docs/contracts/infra.md`. Region `ap-southeast-2`, stack `thatkhong-{stage}`.

| File | Purpose |
|---|---|
| `template.yaml` | 9 DynamoDB tables, 2 S3 buckets, 3 Lambda functions, HTTP API, CloudFront |
| `samconfig.toml` | Region, stack name and defaults for `sam build` and `sam deploy` (`default`/`prod`, `dev`) |
| `scripts/export-requirements.sh` | Writes `requirements.txt` for each service from its `uv.lock` (gitignored output) |
| `tests/test_template.py` | Offline checks of the template against `services/api/app/tables.py` and `infra.md` |

Agents only write and check these files. A person deploys.

## Check offline

```bash
uvx cfn-lint infra/template.yaml
uvx --with pyyaml --with pytest pytest infra/tests
```

## First deploy

The CloudFront URL is only known after the first deploy, and the media bucket CORS and `PUBLIC_BASE_URL` need it.
The template takes it as the parameter `PublicBaseUrl` instead of reading the distribution, which avoids a
dependency cycle (CloudFront needs the HTTP API, the HTTP API needs `ApiFunction`).

1. Create the three SSM parameters by hand (C1a), in `ap-southeast-2`. The template reads them and never creates them:
   - `/thatkhong/{stage}/anthropic-api-key` (SecureString)
   - `/thatkhong/{stage}/session-signing-key` (SecureString, 32 random bytes, base64)
   - `/thatkhong/{stage}/origin-verify-secret` (String)
2. Deploy with `PublicBaseUrl` empty (the default).
3. Read `CloudFrontUrl` from the stack outputs (`https://<id>.cloudfront.net`).
4. Deploy again with `PublicBaseUrl=<that URL>`. This sets `PUBLIC_BASE_URL` on the functions and the CORS origin of
   the media bucket. Until then, uploads from the real site to the media bucket are refused by CORS.

Both steps use the same commands, with the parameter added the second time.

## Build and deploy

Do not build on Windows without a container: Lambda runs arm64 and some packages are native (`pydantic-core`).

```bash
bash infra/scripts/export-requirements.sh           # needs uv
sam validate --lint -t infra/template.yaml
sam build --use-container -t infra/template.yaml    # needs Docker
sam deploy --config-file infra/samconfig.toml       # first deploy
sam deploy --config-file infra/samconfig.toml --parameter-overrides "Stage=prod" "PublicBaseUrl=https://<id>.cloudfront.net"
```

Use `--config-env dev` for the `dev` stage. The `--parameter-overrides` list replaces the one in `samconfig.toml`,
so repeat `Stage=...`. Optional parameters: `AiRuntime` (`lambda` or `agentcore`), `AiAgentRuntimeArn`, `AppVersion`.

`CodeUri` points at `services/api/` and `services/ai/`, so the packages also contain tests and `pyproject.toml`. That
is harmless; dev dependencies are not installed.

### GitHub Actions

`.github/workflows/deploy.yml` runs by hand (`workflow_dispatch`) on `ubuntu-latest`. It signs in to AWS with the access
key of a dedicated IAM user, stored in two repository secrets. (The account's service control policy blocks
`iam:*Provider*`, so an identity provider for GitHub cannot be created.) `seed.yml` uses the same two secrets. Both
workflows stop in their first step if either secret is empty, without printing a value.

Set up, once, by a person:

1. In IAM, create a user only for deploys (no console access).
2. Create an access key for it and save it in the repository secrets `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`
   (Settings, Secrets and variables, Actions, Secrets).
3. Give the user a policy with the permissions below. Scope each one to the stack where it can be scoped.

Permissions the user needs for `sam deploy`, the web upload and `seed.yml`, all in `ap-southeast-2`:

- CloudFormation: create, update and delete stacks and change sets, `cloudformation:DescribeStacks` (also used to read
  the outputs in the web upload and the seed), `GetTemplateSummary`, on `thatkhong-*` and on the SAM transform (`arn:aws:cloudformation:ap-southeast-2:aws:transform/Serverless-2016-10-31`).
- S3: the bucket that SAM creates for artifacts (`aws-sam-cli-managed-default`) and the 2 buckets of the stack (media and
  web). Create the bucket, bucket policy, CORS and encryption settings; `s3:ListBucket` on the bucket ARN, and
  `s3:GetObject`, `s3:PutObject` and `s3:DeleteObject` on `<bucket ARN>/*` (the web upload, run when `deploy_web` is
  on, needs `ListBucket`, `PutObject` and `DeleteObject` on the web bucket).
- Lambda: create, update and delete functions, `AddPermission`, event invoke config, tags, on `thatkhong-*` and
  `tk-*` function names.
- IAM, for the function roles only: `CreateRole`, `DeleteRole`, `GetRole`, `PassRole`, `AttachRolePolicy`,
  `DetachRolePolicy`, `PutRolePolicy`, `DeleteRolePolicy`, `GetRolePolicy`, `TagRole` on `role/thatkhong-*`. Nothing on
  users, providers or other roles.
- API Gateway (HTTP API): create, update and delete APIs, stages, routes and integrations.
- DynamoDB: create, update, describe and delete the tables `tk-<stage>-*`; for the seed, `GetItem`, `PutItem`,
  `UpdateItem`, `Query`, `BatchGetItem`, `TransactWriteItems` on the same tables.
- CloudFront: create and update distributions, origin access control, cache and origin request policies (read),
  `cloudfront:CreateInvalidation` on the distribution, `GetDistribution`, tagging.
- SSM: `ssm:GetParameters` and `ssm:GetParameter` on `arn:aws:ssm:ap-southeast-2:<account>:parameter/thatkhong/*`, so
  CloudFormation can read `{{resolve:ssm:...}}` and the seed can read the signing key.
- CloudWatch Logs: create, delete and describe the log groups of the functions, `PutRetentionPolicy`.

C1a uses the default KMS key `aws/ssm`. With a customer-managed key, the functions also need `kms:Decrypt`.

Safety:

- The key is long-lived. It lives only in the GitHub secrets, never in the repo, an issue or a chat.
- If you suspect it leaked, deactivate it in IAM, create a new one and update the two secrets.
- Delete the access key (and the user) after 11/12, when the deploys are done.

The stack uses no Lambda@Edge and no WAF: neither is in the Free Tier of this account type.

The optional inputs `public_base_url` and `ai_agent_runtime_arn` are passed to SAM only when filled in. Left empty,
the parameter keeps its default on a new stack and its previous value on an update.

## Upload the web app

The `deploy` workflow does this after `Deploy`. The web steps run only when the input `deploy_web` is on (the default)
and `apps/web/package.json` exists in the checkout. They:

1. install with `pnpm install --frozen-lockfile` (Node version from `.nvmrc`);
2. run `pnpm --filter web --fail-if-no-match build` (the real API build, not `build:mock`);
3. run `pnpm --filter web check:bundle` if the script exists; a failure stops the workflow before the upload;
4. read `WebBucketName` and `DistributionId` from the outputs of the stack `thatkhong-<stage>`;
5. upload `apps/web/dist` in three syncs: `assets/` first with `Cache-Control: public, max-age=31536000, immutable`;
   then every other file, `index.html` included, with `no-cache`; then one `sync --delete` to remove old files,
   which leaves the headers of the files just uploaded alone;
6. create a CloudFront invalidation for `/*` without waiting for it.

Turn the web part off by setting `deploy_web` to false when running the workflow. The final step writes `CloudFrontUrl`
to the job summary, with or without the web part. After the first deploy, run the workflow again with `public_base_url`
set to that URL.

## Notes

- **Origin request policy.** `/api/*` uses the managed policy `Managed-AllViewerExceptHostHeader`
  (`b689b0a8-53d0-40ab-baf2-68738e2966ac`): all viewer headers except `Host`, all cookies, all query strings, plus
  the CloudFront viewer headers such as `CloudFront-Viewer-Address`. **After the first deploy, check that
  `CloudFront-Viewer-Address` reaches the Lambda** (for example through a request to the CloudFront URL and a look at
  the function's event in a test invoke). If it does not, the API sees the IP of a CloudFront edge, and the
  per-IP lock on order-code lookups would lock everyone together.
- **No API throttling.** The HTTP API has no stage-wide rate limit: one client making many calls would block everyone,
  and API Gateway's 429 does not follow `ApiErrorResponse`. Limits per IP and per shop belong to C4.
- **Media bucket CORS.** Only `PublicBaseUrl` is allowed in `prod`; `http://localhost:5173` is added in `dev` only.
  A `prod` stack without `PublicBaseUrl` has no CORS configuration at all.
- **Wildcards.** SAM attaches the managed policy `AWSLambdaBasicExecutionRole` to all 3 function roles. It grants
  `logs:CreateLogGroup`, `logs:CreateLogStream` and `logs:PutLogEvents` on `Resource: "*"`. The statements in the
  template have no `*` as an action or a whole resource. The wildcards they do use sit at the end of an ARN:
  `table/tk-{stage}-*`, `${MediaBucket.Arn}/*`, `frames/*`, `references/*`, `runtime-endpoint/*`.
- **Handlers.** `app.pipeline.handler` (C3) and `app.entrypoint.handler` (A5) do not exist yet. The functions deploy
  but fail on invoke until those tasks land.
- **Origin secret.** `ORIGIN_VERIFY_SECRET` is resolved from SSM at deploy time and stored in the function
  configuration, and in the CloudFront origin header. Deploying again with an unchanged template does not read the
  parameter again. To rotate, pin the version in the template (`{{resolve:ssm:/thatkhong/<stage>/origin-verify-secret:N}}`
  in the 3 places it appears: `ApiFunction`, `PipelineFunction`, the CloudFront origin header), raise `N` after each
  change of the parameter, and deploy.
