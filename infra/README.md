# infra/

AWS SAM template for Thật Không?. Spec: `docs/contracts/infra.md`. Region `ap-southeast-2`, stack `thatkhong-{stage}`.

| File | Purpose |
|---|---|
| `template.yaml` | 9 DynamoDB tables, 2 S3 buckets, 3 Lambda functions, HTTP API, CloudFront |
| `samconfig.toml` | Region, stack name and defaults for `sam build` and `sam deploy` (`default`/`prod`, `dev`) |
| `scripts/export-requirements.sh` | Writes `requirements.txt` for each service from its `uv.lock` (gitignored output) |
| `iam/deploy-user-policy.json` | IAM policy for the deploy user (replace `ACCOUNT_ID`; see "GitHub Actions") |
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

Cost and rate limits are stack parameters too (`String`, so they can be changed without touching code):

| Parameter | Default | Environment variable | Workflow input |
|---|---|---|---|
| `DailyCostSoftUsd` | `0.9` | `DAILY_COST_SOFT_USD` (`ApiFunction`, `PipelineFunction`) | `daily_cost_soft_usd` |
| `DailyCostHardUsd` | `1.2` | `DAILY_COST_HARD_USD` (`ApiFunction`, `PipelineFunction`) | `daily_cost_hard_usd` |
| `RateRequestsPerIpDay` | `20` | `RATE_REQUESTS_PER_IP_DAY` (`ApiFunction`) | `rate_requests_per_ip_day` |
| `RateSessionsPerShopDay` | `40` | `RATE_SESSIONS_PER_SHOP_DAY` (`ApiFunction`) | `rate_sessions_per_shop_day` |
| `ExtraBeatEnabled` | `true` | `EXTRA_BEAT_ENABLED` (`ApiFunction`, `PipelineFunction`) | `extra_beat_enabled` |
| `EmailSendingEnabled` | `true` | `EMAIL_SENDING_ENABLED` (`ApiFunction`) | none (the workflow does not pass it; see the note below) |

`EmailSendingEnabled` (`"true"` or `"false"`) decides whether the decision email is really sent (`docs/contracts/api.md`,
"Email quyết định cho người mua"). With `"false"` the record is saved as `not_sent` and no SMTP connection is opened.
The workflow does not pass `EmailSendingEnabled`, so the default `true` applies only on the first deploy. From the second
deploy `sam deploy` reuses the value the parameter had before; whoever set it to `false` by hand must set it back to
`true` by hand.
Two more SSM parameters must exist before an email can go out, created by hand like the three above:
`/thatkhong/{stage}/smtp-sender` (the Gmail address) and `/thatkhong/{stage}/smtp-app-password` (SecureString, a Gmail
app password). `ApiFunction` may read these two and nothing else new. Without them the email is `failed` with
`smtp_auth` and the decision is still saved. The other `SMTP_*` and `RATE_EMAILS_*` variables are fixed in the template
(`smtp.gmail.com`, `587`, 50 per shop and 5 per recipient per UTC day).

On the days of the evaluation run (about 70 requests) deploy with 3 / 4 / 100 / 100. **Deploy again with the defaults
before 04/12.** The `deploy` workflow always passes all four, so every run resets them to the values you choose.

`ExtraBeatEnabled` (`"true"` or `"false"`) switches the P1 extra beat on (`docs/contracts/api.md` section 6). It is on by
default since the web app supports the extra beat (A7a4). The workflow passes it on every run too, so a deploy with
the input unchecked turns it off; the summary of the run prints the value.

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
3. Create the IAM policy from `infra/iam/deploy-user-policy.json`: replace every `ACCOUNT_ID` with the 12-digit account
   number, create it as a **customer managed policy** (IAM, Policies, Create policy, JSON), and attach it to the user.
   A managed policy is limited to 6,144 characters without whitespace. The file is about 3,000, and a test keeps it under
   the limit. (An inline policy on a user is limited to 2,048, so do not paste it there.)

The policy covers `sam deploy`, the web upload (C1c) and `seed.yml` (C5). It grants whole services (`s3:*`, `lambda:*`,
`dynamodb:*`, ...) but only on the resources of this project, for two reasons: CloudFormation calls many extra actions
behind the scenes (`Get...Configuration`, `PutBucketOwnershipControls`, `GetFunctionCodeSigningConfig`,
`DescribeContributorInsights`, `CreateDistributionWithTags`, ...) and the list changes with every new template
property, and an explicit list near the size limit breaks on the first missing action. What this costs: the user can
do anything inside those services on those names (for example delete a bucket or a table named `tk-*`). That is
acceptable here: the account is dedicated to this contest, the key is deleted after 11/12, and nothing outside the
names below is reachable.

**A leaked deploy key leaks more than the stack.** With this policy the key can read the Anthropic key
(`ssm:GetParameter` on `/thatkhong/*`, decrypted with the default `aws/ssm` key), run any code as a function role
(`lambda:UpdateFunctionCode` on `tk-*`), make the media bucket public (`s3:PutBucketPolicy`,
`PutBucketPublicAccessBlock`) and dump every table (`dynamodb:Scan`). If the deploy key may have leaked, deactivate it,
rotate the Anthropic key on the Console and update `/thatkhong/<stage>/anthropic-api-key`, then rotate the session
signing key and the origin secret.

- CloudFormation: `cloudformation:*` on the stacks `thatkhong-*` and `aws-sam-cli-managed-default`. `resolve_s3 = true` in
  `samconfig.toml` makes `sam deploy` create and read that second stack, which holds the artifact bucket. The SAM transform
  needs `CreateChangeSet` and `CreateStack` on `arn:aws:cloudformation:ap-southeast-2:aws:transform/Serverless-2016-10-31`.
  `ValidateTemplate` and `GetTemplateSummary` have no resource-level scope, so their `Resource` is `*`.
- S3: `s3:*` on `tk-*-media-<account>`, `tk-*-web-<account>` and `aws-sam-cli-managed-default-samclisourcebucket-*`, each as
  bucket and as `/*`. This covers creating and configuring the buckets, the web upload (`deploy_web`: `s3:ListBucket`,
  `s3:PutObject` and `s3:DeleteObject` on the web bucket, `cloudformation:DescribeStacks` to read its name) and the seed.
- Lambda: `lambda:*` on `function:tk-*` (the functions are `tk-<stage>-api`, `-pipeline` and `-ai`).
- IAM, written out and not a wildcard: only the function roles SAM generates (`role/thatkhong-*`): `CreateRole`,
  `DeleteRole`, `GetRole`, `UpdateRole`, `UpdateRoleDescription`, `UpdateAssumeRolePolicy`, `TagRole`, `UntagRole`,
  `PutRolePolicy`, `DeleteRolePolicy`, `GetRolePolicy`, `ListRolePolicies`, `ListAttachedRolePolicies`.
  `AttachRolePolicy` and `DetachRolePolicy` are allowed only for the managed policy `AWSLambdaBasicExecutionRole`, and
  `iam:PassRole` only to `lambda.amazonaws.com`. Nothing on users, providers or other roles.
- API Gateway: `apigateway:*` on `/apis*` and `/tags/*` (HTTP API).
- DynamoDB: `dynamodb:*` on `table/tk-*` and `table/tk-*/index/*`.
- CloudFront: `cloudfront:*` on `*`. CloudFront cannot scope most actions by resource (the ids do not exist before the
  resource is created), so there is no ARN to write. The web upload needs `cloudfront:CreateInvalidation`.
- SSM: only `GetParameter`, `GetParameters` and `DescribeParameters` on `parameter/thatkhong/*`, so CloudFormation can read
  `{{resolve:ssm:...}}` and the seed can read the signing key.
- CloudWatch Logs: `logs:*` on the log groups `/aws/lambda/tk-*` and `/aws/lambda/thatkhong-*`.

`infra/tests/test_template.py` checks that every resource name in `template.yaml` (buckets, functions, tables, log groups,
function roles) matches one of these ARNs for the stages `prod` and `dev`, and that the wildcards stay on this list of
services.

If a deploy still stops with AccessDenied, open the failed event of the stack (CloudFormation console, or the step
output) and read the action in the "Resource handler returned message" text, for example
`... is not authorized to perform: s3:PutBucketWebsite on resource ...`. Add the action to the matching statement in
`infra/iam/deploy-user-policy.json` (or the missing resource ARN, if the message names a resource the file does not
cover), update the managed policy in IAM, and run the workflow again.

C1a uses the default KMS key `aws/ssm`. With a customer-managed key, the functions also need `kms:Decrypt`.

Safety:

- The key is long-lived. It lives only in the GitHub secrets, never in the repo, an issue or a chat.
- If you suspect it leaked, deactivate it in IAM, create a new one and update the two secrets.
- Delete the access key (and the user) after 11/12, when the deploys are done.

The stack uses no Lambda@Edge and no WAF: neither is in the Free Tier of this account type.

The workflow checks the four limits before the build: numbers only, soft cap not above hard cap, hard cap at most
10 USD per day. The Summary step prints the values in use.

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
