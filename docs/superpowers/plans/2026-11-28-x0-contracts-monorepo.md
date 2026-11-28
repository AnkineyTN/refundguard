# X0 — Contracts + Monorepo Skeleton Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the shared JSON Schemas in `contracts/` as the source of truth, generate TS types and Pydantic v2 models from them with one command (`pnpm contracts:gen`), and prove that both sides import them and accept the `docs/04` examples. This is roadmap item X0 and gate M0.

**Architecture:** Five hand-written draft 2020-12 schema files (`common` + the 4 named in AGENTS.md) reference each other with `<file>#/$defs/<name>`. A small TS bundler merges them into one schema with local refs only. That single bundle feeds `json-schema-to-typescript` (one `index.ts`) and `datamodel-code-generator` (one `generated.py`), so no type is emitted twice. Cross-field rules that codegen can't express (kind ↔ params, first step is the code step) live in defs flagged `"x-validation-only": true`. They are enforced by ajv and stripped before codegen.

**Tech Stack:** Node 22, pnpm workspaces, TypeScript (strict), vitest, ajv (`ajv/dist/2020`) + ajv-formats, json-schema-to-typescript, tsx; Python 3.12, uv, Pydantic v2, datamodel-code-generator, pytest.

**Spec:** `docs/04-api-contracts.md` §3 (schemas), `docs/03-data-model.md` §2 (enums), `docs/05-ai-pipeline.md` §2–4 (params, observations, hint codes, signals, hard rules), `docs/07-roadmap.md` X0, `AGENTS.md`.

## Global Constraints

- JSON Schema draft 2020-12 (`"$schema": "https://json-schema.org/draft/2020-12/schema"`).
- Contract field names are `snake_case`; enum values are `lower_snake_case`, identical to `docs/03` §2.
- `schema_version` is `const "1.0"` on every AI-service payload that carries it.
- Every object has `"additionalProperties": false`. Every `$def` (except validation-only ones) has a PascalCase `title`, which is the generated type name. No anonymous inline objects: each nested object is its own `$def`.
- Nullable convention: primitives use `"type": ["string", "null"]`; refs use `"anyOf": [{"$ref": …}, {"type": "null"}]`.
- Node 22 (`.nvmrc` = `22`), pnpm pinned through `packageManager` in the root `package.json` (current pnpm 10.x); Python `>=3.12,<3.13`, managed with uv (`uv.lock` committed).
- TS `strict: true`. Code, identifiers, commits and logs in English. Example payload text that users see stays in Vietnamese, copied from `docs/04`.
- Conventional Commits; work on branch `feat/X0-contracts`.
- Out of scope: apps/web, apps/bff, FastAPI app code, BFF camelCase types (B1/C2 own them).

## Review Focus

1. **camelCase key in a snake_case payload** (for example, the BFF forwards `hiddenCount` without converting it): it must be rejected by ajv, Pydantic (`extra=forbid`) and TS. Tests: Task 2 invalid example `capture_meta.camel-case-key`, Task 4 `@ts-expect-error`, Task 5 Pydantic rejection.
2. **Legitimate nulls**: the model can't read the code (`code_read: null`, `finger_count: null`), or a late frame has no image (`s3_key: null`, `observations: null`). These must validate on both sides. Tests: valid examples `check_step_result.code-unreadable` and `verdict_request.docs` (which contains a late frame), checked in Task 2 (ajv) and Task 5 (Pydantic).
3. **Timestamps**: `2026-11-29T08:00:00.120Z` (milliseconds + Z) must be accepted, and a naive `2026-11-29T08:00:00` rejected, because the server-clock deadline rule depends on unambiguous times. Tests: invalid `capture_meta.naive-datetime` in ajv (Task 2) and Pydantic `AwareDatetime` (Task 5).
4. **Stale generated code after a schema edit**: `pnpm contracts:check` must exit non-zero. Test: the Task 6 verification step mutates a schema, runs the check, then reverts.
5. **A kind/params mismatch only ajv catches** (`code_with_product` without `code`, `defect_closeup` with `fingers`): Pydantic and TS don't enforce it. Tests: ajv invalid examples in Task 2; the Task 5 Python test keeps an explicit `AJV_ONLY` set so the gap stays visible.

---

### Task 1: Move docs into the documented layout and create the branch

AGENTS.md says the repo root holds `AGENTS.md` and `docs/`. Today the content sits one level too deep (`docs/AGENTS.md`, `docs/docs/*.md`). Nothing is committed yet.

**Files:**
- Move: `docs/AGENTS.md` → `AGENTS.md`; `docs/docs/*.md` → `docs/*.md`
- Replace: `docs/CLAUDE.md` symlink → root `CLAUDE.md -> AGENTS.md`
- Create: `docs/superpowers/plans/2026-11-28-x0-contracts-monorepo.md` (copy of this plan)
- Create: `.gitignore` (`node_modules/`, `.venv/`, `__pycache__/`, `.env*` with `!.env.example`, `dist/`, `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`), `.nvmrc` (`22`), `.editorconfig` (utf-8, lf, 2 spaces, 4 for `*.py`)

- [ ] **Step 1:** `git switch -c feat/X0-contracts`, then run the moves above with `mv` (the files are untracked) and recreate the symlink with `ln -s AGENTS.md CLAUDE.md` at the root.
- [ ] **Step 2: Verify:** `ls docs` lists `00-…08-*.md` plus `superpowers/`; `readlink CLAUDE.md` prints `AGENTS.md`; `docs/docs` no longer exists.
- [ ] **Step 3: Commit:** `git add -A && git commit -m "docs: move project docs to documented repo layout"`

---

### Task 2: Schemas, examples and ajv contract tests

**Files:**
- Create: `package.json` (root), `pnpm-workspace.yaml` (`packages: ["apps/*", "contracts"]`)
- Create: `contracts/package.json` (`@refundguard/contracts`, `private`, `"type": "module"`), `contracts/tsconfig.json`
- Create: `contracts/{common,capture-meta,challenge,check-step,verdict}.schema.json`
- Create: `contracts/examples/valid/*.json`, `contracts/examples/invalid/*.json`
- Create: `contracts/scripts/schemas.ts`, `contracts/test/examples.test.ts`

**Interfaces:**
- Produces (in `contracts/scripts/schemas.ts`):
  - `interface SchemaFile { fileName: string; schema: JsonSchema }` (`JsonSchema = Record<string, unknown>`)
  - `loadSchemaFiles(dir: string): SchemaFile[]` reads `*.schema.json` sorted by name.
  - `createAjv(schemas: JsonSchema[]): Ajv2020` returns `strict: true`, `allErrors: true`, ajv-formats applied, the `x-validation-only` keyword registered as an annotation, and every schema added by `$id`.
  - `defLocations(files: SchemaFile[]): Map<string, string>` maps a def name to the file that declares it.
- Example file naming: `<def_name>.<case>.json`, where `<def_name>` is the snake_case `$defs` key it must validate against.

**Schema content.** Each file: `$id` = its filename. For a file with a main type, the root is `{"$ref": "#/$defs/<main>"}`. Def key → `title`:

| File | `$defs` (key → title: shape) |
|---|---|
| `common` (no root ref) | `schema_version`→SchemaVersion: const `"1.0"` · `refund_reason`→RefundReason · `step_kind`→StepKind · `step_status`→StepStatus · `frame_outcome`→FrameOutcome (`pass fail unclear late`) · `step_check_outcome`→StepCheckOutcome (`pass fail unclear`) · `image_quality`→ImageQuality · `product_side`→ProductSide (6 sides) · `visible_side`→VisibleSide (6 sides + `unknown`) · `defect_type`→DefectType (10 values, `docs/03`) · `signal_key`→SignalKey · `hint_code`→HintCode (the 17 codes in `docs/05` §3.3) · `llm_purpose`→LlmPurpose · `llm_provider`→LlmProvider (`openai anthropic`) · `llm_usage`→LlmUsage {purpose, provider, model, input_tokens, output_tokens, latency_ms (int ≥ 0), ok; optional `error_code` string\|null} · `product_ref`→ProductRef {sku, name: minLength 1} · `step_params`→StepParams {all optional: `code` pattern `^[ACDEFHJKMNPRTUVWXY34679]{4}$`, `fingers` int 1–5, `side` ProductSide} · `step_kind_params_rule` (validation-only, see below) |
| `capture-meta` | `capture_meta`→CaptureMeta {all required: `captured_at_client`, `step_shown_at_client` (date-time), `camera_label` (string, may be `""`), `facing_mode`, `track_width`, `track_height`, `hidden_count` (int ≥ 0), `device_is_mobile`, `camera_restarted` (bool), `user_agent`} · `facing_mode`→FacingMode (`environment user unknown`) |
| `challenge` | `challenge`→Challenge {schema_version, challenge_version, seed (minLength 1), steps: ChallengeStep[] minItems 1} + `allOf` → `challenge_first_step_rule` · `challenge_step`→ChallengeStep {index int ≥ 0, kind, instruction_vi minLength 1, params StepParams, time_limit_s int ≥ 1} + `allOf` → `step_kind_params_rule` · `challenge_request`→ChallengeRequest {request_id, reason, product ProductRef, attempt_no 1–3, focus_signal SignalKey\|null, seed string\|null} · `step_variant_request`→StepVariantRequest {seed, reason, step VariantSourceStep, attempt_no int ≥ 2} · `variant_source_step`→VariantSourceStep {index, kind, params} + rule · `challenge_first_step_rule` (validation-only: `{"properties":{"steps":{"prefixItems":[{"properties":{"kind":{"const":"code_with_product"}},"required":["kind"]}]}}}`). The step-variant response is a `ChallengeStep`. |
| `check-step` | root → `check_step_result` · `check_step_request`→CheckStepRequest {schema_version, request_id, reason, description maxLength 500, product ProductRef, step CheckStepStep, attempt_no int ≥ 1, frame FrameRef} · `check_step_step`→CheckStepStep {index, kind, params, instruction_vi} + rule · `frame_ref`→FrameRef {s3_key minLength 1} · `observations`→Observations {required: image_quality, product_visible, screen_bezel_visible; optional, each nullable: paper_visible, code_read, hand_visible, finger_count (int ≥ 0), near_defect, defect_visible, defect_type, defect_location, visible_side, label_visible, label_text, box_open, items_visible (string[]), item_count (int ≥ 0), order_code_read} · `check_step_result`→CheckStepResult {schema_version, outcome StepCheckOutcome, observations, hint_code HintCode\|null, hint_vi string\|null, phash pattern `^[0-9a-f]{16}$`, prompt_version, llm_usage LlmUsage[]} |
| `verdict` | root → `verdict` · `verdict_request`→VerdictRequest {schema_version, request_id, request_code pattern `^HS-[A-HJ-NP-Z2-9]{6}$`, reason, description, product VerdictProduct, challenge VerdictChallenge, duplicates Duplicate[], previous_verdict Verdict\|null} · `verdict_product`→VerdictProduct {sku, name, description, reference_images ReferenceImage[]} · `reference_image`→ReferenceImage {s3_key} · `verdict_challenge`→VerdictChallenge {attempt_no, steps VerdictStep[]} · `verdict_step`→VerdictStep {index, kind, status StepStatus, frames VerdictFrame[]} · `verdict_frame`→VerdictFrame {attempt_no, params, s3_key string\|null, outcome FrameOutcome, observations (ref `check-step.schema.json#/$defs/observations`)\|null, issued_at, received_at (date-time), capture_meta (ref `capture-meta.schema.json#/$defs/capture_meta`)} · `duplicate`→Duplicate {frame_s3_key, match_type, distance int 0–64, other_request_code string\|null} · `match_type`→MatchType · `signal`→Signal {key, value 0–1, weight 0–1, status, evidence_vi, frame_refs string[]} · `signal_status`→SignalStatus · `verdict_label`→VerdictLabel · `hard_rule`→HardRule {code, message_vi} · `hard_rule_code`→HardRuleCode (6 codes) · `defect`→Defect {type DefectType, location_vi string\|null, description_vi string\|null} · `verdict_messages`→VerdictMessages {to_seller_vi, to_buyer_accept_vi, to_buyer_reshoot_vi, to_buyer_reject_vi} · `verdict`→Verdict {schema_version, request_id, score int 0–100, label, low_confidence, signals Signal[] minItems 6 maxItems 6, weakest_signal SignalKey, hard_rules HardRule[], defect, summary_vi, messages, suggested_focus SignalKey\|null, prompt_version, llm_usage LlmUsage[]} |

All listed properties are required unless marked optional. `step_kind_params_rule` = `{"x-validation-only": true, "allOf": [four if/then]}`. Each `if` is `{"required":["kind"],"properties":{"kind":{…}}}`, and the `then` constrains `params`:
- `code_with_product` → `required: ["code"]`, `maxProperties: 1`
- `fingers_with_product` | `fingers_at_defect` → `required: ["fingers"]`, `maxProperties: 1`
- `side_view` → `required: ["side"]`, `maxProperties: 1`
- the other 4 kinds → `maxProperties: 0`

**Examples.** Valid examples (copy the `docs/04` examples and complete their `…` placeholders with realistic values): `challenge.docs`, `challenge_request.docs`, `step_variant_request.docs`, `challenge_step.variant-response`, `check_step_request.docs`, `check_step_result.docs`, `check_step_result.code-unreadable` (outcome `unclear`, `code_read: null`, `hint_code: "code_unreadable"`), `capture_meta.docs` (`camera_label: ""`, times with ms + Z), `verdict_request.docs` (includes a `late` frame with `s3_key: null` and `observations: null`; the duplicate uses `other_request_code: "HS-ABC234"`), `verdict.docs`, `verdict.no-reference` (reference_match `skipped`, `low_confidence: true`).

Invalid examples: `challenge.code-bad-alphabet` (code `K0Q2`), `challenge.first-step-not-code`, `challenge_step.fingers-out-of-range` (6), `challenge_step.code-kind-missing-code` (`params: {}`), `challenge_step.plain-kind-with-params` (`defect_closeup` + `{fingers: 3}`), `check_step_result.outcome-late`, `check_step_result.phash-uppercase`, `verdict.five-signals`, `verdict.score-101`, `verdict.schema-version-1-1`, `verdict_request.bad-request-code` (`HS-ABC123`), `capture_meta.camel-case-key` (`hiddenCount`), `capture_meta.naive-datetime`.

- [ ] **Step 1: Write the failing test** `contracts/test/examples.test.ts`: `describe.each` over the files in `examples/valid` → `it("<file> is valid")` validates the file against `ajv.getSchema(\`${defLocations.get(def)}#/$defs/${def}\`)` and expects `true` (print `ajv.errorsText` on failure); same over `examples/invalid` expecting `false`. Also add `it("every example targets a known def")`.
- [ ] **Step 2: Run** `pnpm install && pnpm --filter @refundguard/contracts test`. Expected: FAIL (no schemas or helpers yet).
- [ ] **Step 3: Implement** `schemas.ts`, then the 5 schema files and the examples per the tables above. Root `package.json` scripts: `"test": "pnpm -r test"`. Contracts script: `"test": "vitest run --typecheck"`.
- [ ] **Step 4: Run** the same command. Expected: PASS, 11 valid + 13 invalid cases.
- [ ] **Step 5: Commit:** `git commit -m "feat(contracts): add JSON schemas, examples and ajv contract tests"`

---

### Task 3: Schema bundler

**Files:**
- Create: `contracts/scripts/bundle.ts`, `contracts/test/bundle.test.ts`
- Modify: `contracts/test/examples.test.ts` (also run every case against the bundle)

**Interfaces:**
- Consumes: `SchemaFile`, `loadSchemaFiles`, `createAjv` (Task 2).
- Produces:
  - `bundleSchemas(files: SchemaFile[]): JsonSchema` returns `{ $schema, $id: "bundle.schema.json", title: "RefundGuardContracts", type: "object", additionalProperties: false, $defs }`, with `$defs` keys sorted and every `$ref` rewritten to `#/$defs/<name>`.
  - `toCodegenSchema(bundle: JsonSchema): JsonSchema` deep-copies the bundle, deletes every def with `x-validation-only: true`, removes `allOf` members that `$ref` a deleted def, and drops `allOf` when it ends up empty.
  - `class ContractBundleError extends Error`.

Ref rewriting walks the whole tree (objects and arrays). An accepted `$ref` matches `^(?:[a-z0-9-]+\.schema\.json)?#/\$defs/([a-z0-9_]+)$`.

- [ ] **Step 1: Write failing tests** in `bundle.test.ts`:
  - `rewrites cross-file refs`: the bundle of the real contracts contains no `$ref` that doesn't start with `#/$defs/`.
  - `throws on duplicate def name across files`: expect `ContractBundleError` with both filenames in the message.
  - `throws on unknown def` (`common.schema.json#/$defs/nope`) and on `throws on non-local ref` (`https://x/y.json`).
  - `throws when a def has no title` (validation-only defs are exempt).
  - `throws when $id != fileName`.
  - `codegen schema has no validation-only defs or dangling refs`.

  In `examples.test.ts`, add a second `describe.each` mode that validates each example against `bundle#/$defs/<def>` with the same expectations.
- [ ] **Step 2: Run** `pnpm --filter @refundguard/contracts test`. Expected: FAIL (`bundle.ts` missing).
- [ ] **Step 3: Implement** `bundle.ts`.
- [ ] **Step 4: Run.** Expected: PASS (the bundle and per-file validation give identical results).
- [ ] **Step 5: Commit:** `feat(contracts): bundle schemas into a single local-ref schema`

---

### Task 4: TS generation and `pnpm contracts:gen`

**Files:**
- Create: `contracts/scripts/gen.ts`, `contracts/generated/bundle.schema.json`, `contracts/generated/index.ts` (both generated, both committed)
- Create: `contracts/test/types.test-d.ts`, `contracts/test/generated-names.test.ts`
- Modify: root `package.json` (`"contracts:gen": "pnpm --filter @refundguard/contracts gen"`), `contracts/package.json` (`"gen": "tsx scripts/gen.ts"`; `exports`: `"./types": "./generated/index.ts"`, `"./bundle.schema.json": "./generated/bundle.schema.json"`)

**Interfaces:**
- Consumes: `loadSchemaFiles`, `bundleSchemas`, `toCodegenSchema`.
- Produces: the type-only module `@refundguard/contracts/types`, which exports one TS type per titled def (consumers use `import type`). It also produces the runtime-validation bundle `@refundguard/contracts/bundle.schema.json`. `gen.ts` exports `generateTs(codegen: JsonSchema): Promise<string>` for reuse in Task 5.

`gen.ts` resolves the repo root from `import.meta.url`. It writes the bundle as `JSON.stringify(b, null, 2) + "\n"`, then compiles with `compile(codegen, "RefundGuardContracts", { additionalProperties: false, unreachableDefinitions: true, ignoreMinAndMaxItems: true, bannerComment: "/* eslint-disable */\n// GENERATED by `pnpm contracts:gen` from contracts/*.schema.json. Do not edit." })`. `ignoreMinAndMaxItems` keeps `signals` as `Signal[]` rather than a tuple.

- [ ] **Step 1: Write failing tests:**
  - `generated-names.test.ts`: the set of `export (interface|type) (\w+)` names in `generated/index.ts` equals `{"RefundGuardContracts"} ∪ titles of toCodegenSchema(bundle).$defs`. This catches auto-named extras such as `Params1`.
  - `types.test-d.ts`:
    - a code step literal `satisfies ChallengeStep`;
    - `// @ts-expect-error` on a `ChallengeStep` with an extra key `foo`;
    - `// @ts-expect-error` on `const o: StepCheckOutcome = "late"`, while `const f: FrameOutcome = "late"` compiles;
    - `// @ts-expect-error` on a `CaptureMeta` literal using `hiddenCount`;
    - `expectTypeOf<Verdict["signals"]>().toEqualTypeOf<Signal[]>()`;
    - `expectTypeOf<VerdictFrame["s3_key"]>().toEqualTypeOf<string | null>()`.
- [ ] **Step 2: Run** `pnpm --filter @refundguard/contracts test`. Expected: FAIL (`generated/index.ts` missing).
- [ ] **Step 3: Implement** `gen.ts` (TS half only), then run `pnpm contracts:gen`.
- [ ] **Step 4: Run tests.** Expected: PASS. Run `pnpm contracts:gen` a second time; `git status --porcelain contracts/generated` stays empty after committing (the output is deterministic).
- [ ] **Step 5: Commit:** `feat(contracts): generate TypeScript types via contracts:gen`

---

### Task 5: Pydantic generation and the Python import check

**Files:**
- Create: `services/ai/pyproject.toml`, `services/ai/.python-version` (`3.12`), `services/ai/uv.lock`, `services/ai/app/__init__.py`, `services/ai/app/schemas/__init__.py`, `services/ai/app/schemas/generated.py` (generated, committed)
- Create: `services/ai/tests/contracts/test_examples.py`
- Modify: `contracts/scripts/gen.ts` (add the Python step)

`pyproject.toml`: project `refundguard-ai`, `requires-python = ">=3.12,<3.13"`, dependency `pydantic>=2.9`. The `dev` dependency group has `pytest`, `ruff`, `mypy`, `datamodel-code-generator`. Set `[tool.ruff] extend-exclude = ["app/schemas/generated.py"]` and `[tool.pytest.ini_options] testpaths = ["tests"]`. FastAPI is not added here (A's plan does that).

**Interfaces:**
- Produces: `app.schemas.generated` with one Pydantic v2 model or enum per title (for example `from app.schemas.generated import Challenge, CheckStepResult, Verdict, VerdictRequest, CaptureMeta`). Enums subclass `str`.

The gen step writes `toCodegenSchema(bundle)` to a temp file and runs, from the repo root:

```
uv run --project services/ai --frozen datamodel-codegen --input <tmp> --input-file-type jsonschema
  --output services/ai/app/schemas/generated.py --output-model-type pydantic_v2.BaseModel
  --target-python-version 3.12 --use-title-as-name --use-standard-collections --use-union-operator
  --use-double-quotes --field-constraints --use-subclass-enum --output-datetime-class AwareDatetime
  --extra-fields forbid --disable-timestamp
  --custom-file-header "# GENERATED by `pnpm contracts:gen` from contracts/*.schema.json. Do not edit."
```

If the installed version rejects a flag, check `datamodel-codegen --help` and use the equivalent. `forbid`, `AwareDatetime` and no-timestamp output are required.

- [ ] **Step 1: Write the failing test** `test_examples.py`. Load `contracts/generated/bundle.schema.json` and map each def key to its `title`.
  - `test_valid_example_parses[<file>]`: `getattr(generated, title).model_validate(json)` succeeds.
  - `test_invalid_example_rejected[<file>]`: `pytest.raises(ValidationError)` for every invalid example not in `AJV_ONLY = {"challenge.first-step-not-code", "challenge_step.code-kind-missing-code", "challenge_step.plain-kind-with-params"}`. Add a comment saying the A2 generator code enforces these.
  - `test_ajv_only_cases_exist`: every name in `AJV_ONLY` exists under `examples/invalid`.
- [ ] **Step 2: Run** `cd services/ai && uv sync && uv run pytest tests/contracts -v`. Expected: FAIL (`ImportError: app.schemas.generated`).
- [ ] **Step 3: Implement** the Python step in `gen.ts`, then run `pnpm contracts:gen`.
- [ ] **Step 4: Run** pytest again. Expected: PASS (11 valid, 10 invalid). Running `pnpm contracts:gen` again leaves the tree unchanged.
- [ ] **Step 5: Commit:** `feat(contracts): generate Pydantic v2 models for services/ai`

---

### Task 6: `contracts:check`, CI and doc updates

**Files:**
- Modify: root `package.json`: `"contracts:check": "pnpm contracts:gen && test -z \"$(git status --porcelain -- contracts/generated services/ai/app/schemas/generated.py)\""`
- Create: `.github/workflows/ci.yml`, job `contracts` on `pull_request` and push to `main`: checkout → `pnpm/action-setup` → `actions/setup-node` (node 22, pnpm cache) → `astral-sh/setup-uv` → `pnpm install --frozen-lockfile` → `uv sync --project services/ai --frozen` → `pnpm contracts:check` → `pnpm --filter @refundguard/contracts test` → `uv run --project services/ai pytest tests/contracts` (run inside `services/ai`). The web/bff/ai lint jobs are added by their owners later.
- Modify: `AGENTS.md` repo tree. Add `common.schema.json`, `examples/`, `generated/`, `scripts/` under `contracts/`, and add `pnpm contracts:check` to the commands.
- Modify: `docs/04-api-contracts.md` §3 intro. Document the `common` file, the bundle, the generated paths (`contracts/generated/index.ts`, `services/ai/app/schemas/generated.py`), the nullable convention, and that kind↔params and first-step rules are ajv-only. Change the `HS-ABC123` example to `HS-ABC234` (`1` is not in the code alphabet).

- [ ] **Step 1: Verify the check passes:** `pnpm contracts:check; echo $?` prints `0`.
- [ ] **Step 2: Verify the check catches drift (Review Focus 4):** add `"description": "x"` to `contracts/capture-meta.schema.json#/$defs/capture_meta`, run `pnpm contracts:check; echo $?` and expect a non-zero exit. Then `git checkout -- contracts` and regenerate, so `git status` is clean.
- [ ] **Step 3: Verify the whole X0 gate locally:** `pnpm install --frozen-lockfile && pnpm contracts:check && pnpm --filter @refundguard/contracts test && (cd services/ai && uv run pytest)` — all green.
- [ ] **Step 4: Commit:** `ci: verify generated contracts are up to date` (CI.yml + package.json), then `docs: describe contracts layout and codegen` (AGENTS.md + docs/04).

## Verification (end-to-end, X0 gate)

- The schemas live in `contracts/`, and `pnpm contracts:gen` runs from a clean clone after `pnpm install` + `uv sync`.
- TS side: `import type { Challenge } from "@refundguard/contracts/types"` typechecks (Task 4 tests).
- Python side: `from app.schemas.generated import Challenge` works and every `docs/04` example parses (Task 5 tests).
- `pnpm contracts:check` fails on drift (Task 6 Step 2). Once the branch is pushed, the CI `contracts` job is green.
