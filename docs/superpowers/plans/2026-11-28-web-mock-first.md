# Mock-first Web App (apps/web) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

## Revision 2 (28/11) — approved with corrections; these win over the rest of this file

1. **No case conversion for contract objects.** `Verdict`, `CaptureMeta` and step `params` stay snake_case end to end. No `CamelCasedDeep`, `VerdictView`, `CaptureMetaView`, `toCamelDeep`/`toSnakeDeep`; `src/api/case.ts` is not created.
2. **Generated types and client.** `contracts/bff.openapi.yaml` → `@refundguard/contracts/bff` (openapi-typescript); typed client on `openapi-fetch`; typed MSW handlers via `openapi-msw`. One thin wrapper `src/api/client.ts` (envelope → `ApiError`, `X-Requested-With: rg-web` on mutations, `credentials: "same-origin"`). No hand-written `types.ts` / endpoint registry / `expectedKeys`; DEV validates only Verdict, CaptureMeta and step params with ajv.
3. **Mode switch per group.** `VITE_API_REAL=public,buyer,seller`. The `buyer` group (create, exchange, request, challenges, next-step, frames, tracking-link) switches as a unit. No per-endpoint dev-panel toggles.
4. **Verdict fixtures are chosen, not edited.** `buildVerdict` patches only `request_id` and `frame_refs` (→ real mock `frame_id`s). Never `score`, signal `value`s or `label`. Missing combination → new fixture JSON that validates.
5. **New endpoints/fields in mock and UI:** `demo-login` (W-02 quick login), `stats` (W-21), `tracking-link` + `localStorage` (W-15), `buyerStatus` + `lastChallengeStatus` (W-13/14/15 routing), `frameId`, `ALREADY_EXISTS`, `meta` validation (G14).
6. **Mock is per browser.** Fixed banner "Chế độ mock — dữ liệu chỉ lưu trên trình duyệt này". Mock demos run buyer + seller on one device (seller pages usable on a phone). No shared mock server.
7. **Frame images persist** in IndexedDB (`idb-keyval`) keyed by `frameId`; `reset()` clears it. Placeholder only for genuinely missing blobs.
8. **Lean mock.** Implement BR-06/07/08/09/10/13, idempotent `next-step`, G10 transitions, G14. BR-02 = per-email only; `batch_alert` = seed data; `analysis_failed` = scenario flag.
9. **Infra.** `infra/caddy/Dockerfile` gets `ARG WEB_BUILD=build` → `pnpm --filter web $WEB_BUILD`; staging uses `WEB_BUILD=build:mock`. No `/mock/` sub-path. No staging yet → `vite preview` + `cloudflared` quick tunnel per slice.
10. **Testing budget.** Unit: store rules of (8) incl. deadline/grace boundary, attempts + new params, idempotent next-step, `service_busy`, idle expiry, reshoot limit, G10; every `src/camera/*` primitive; `time.ts`; `captureMachine`. Component tests only for "buyer never sees score/label" and "reshoot hidden when `canReshoot` false". Playwright: E-01 only (after Slice 3); E-02/03/12 are TODOs. Review Focus 1–5 kept.

**Execution:** three vertical slices, each deployable. Slice 1 = B1 lean + B2 (+ infra). Slice 2 = B5.1–B5.3. Slice 3 = B4.1, B3, B4.2–B4.4, Playwright E-01. Branches (stacked): `docs/contracts-gaps-g1-g15` → `feat/B1-B2-buyer-request` → `feat/B5-capture-screen` → `feat/B3-B4-seller-review`.

**Goal:** Build `apps/web` so that buyer and seller can click through the whole product on a real phone over HTTPS against an in-browser stateful mock backend (MSW), then move to the real BFF one endpoint at a time without touching UI code.

**Architecture:**
- **One typed API client.** Every `/api/*` call goes through `src/api/client.ts`. The types come from the generated contracts, plus camelCase BFF types derived from `docs/04`.
- **MSW intercepts at the network layer, in dev and in production builds.** Its handlers delegate to a pure, clock-injected mock store that implements the `docs/03` state machines and BR-02/06/07/08/09/10/13. The store persists to `localStorage`.
- **Per-endpoint real/mock switch.** An endpoint switched to real is passed through by MSW, so the client and UI never know which side answered.
- **Real camera.** B5 always uses `getUserMedia` + canvas, in mock mode too.

**Tech Stack:** React 19, Vite, TypeScript (strict), React Router 7 (data router), TanStack Query 5, Tailwind 4 + shadcn/ui, MSW 2, `qrcode` (QR to data URL), Vitest + Testing Library + jsdom, Playwright, ajv (dev only, via `@refundguard/contracts`).

**Spec:** `docs/01-product-spec.md` (screens W-xx, BR-01…16), `docs/03-data-model.md` (enums, state machines), `docs/04-api-contracts.md` (BFF API §1, schemas §3), `docs/05-ai-pipeline.md` §2 (challenge generation), §3.3 (hint codes), §4 (signals, hard rules), `docs/06-infra-deployment.md` §4 (Caddy), `docs/07-roadmap.md` (B1–B5 gates, §5 cuts), `docs/08-testing-demo.md` (E-01…E-12, device table).

## Global Constraints

- UI copy is Vietnamese. Code, identifiers, commits and logs are English. The verdict label copy is exactly "Gợi ý chấp nhận / Gợi ý xem kỹ / Gợi ý từ chối" (AGENTS rule 8).
- No `<input type="file">` anywhere under `src/features/buyer/` or `src/camera/`; only `getUserMedia` + canvas (rule 7). Seller W-24 may use a file input.
- No `fetch(` outside `src/api/client.ts` (enforced by an ESLint `no-restricted-globals` rule with an override for that file).
- Types: import contract types from `@refundguard/contracts/types`. BFF response types live only in `src/api/types.ts`, derived from `docs/04` §1. Where a BFF payload embeds a contract payload, use `CamelCasedDeep<…>` of the contract type rather than retyping it. Never invent fields; gaps go in §11.
- Mutations send the header `X-Requested-With: rg-web`. Use `credentials: "same-origin"`; sessions are the `rg_buyer` / `rg_seller` cookies.
- Error envelope: `{ "error": { "code", "message", "details" } }`. Codes come from `docs/04` §0.
- Enum values are `lower_snake_case` everywhere, including camelCase payloads.
- Mock constants mirror `.env.bff` defaults: `UPLOAD_GRACE_S=3`, `MAX_STEP_ATTEMPTS=2`, `MAX_CHALLENGES_PER_REQUEST=3`, `CHALLENGE_IDLE_TIMEOUT_MIN=15`, `REQUEST_RATE_PER_IP_HOUR=30`, `REQUEST_RATE_PER_EMAIL_HOUR=5`, `BATCH_ALERT_MIN_REQUESTS=3`, `BATCH_ALERT_WINDOW_DAYS=7`.
- Challenge generation (mock) follows `docs/05` §2.1–2.2:
  - Step 0 is always `code_with_product`.
  - Steps 1–3 are the reason pool, shuffled.
  - The code is 4 characters from `ACDEFHJKMNPRTUVWXY34679`.
  - Fingers are 1–5 and never repeat within a challenge.
  - Side is one of `front|back|left|right|top|bottom`.
  - Time limits: `code_with_product` 60 s, `box_contents` 30 s, all others 20 s.
- Capture: JPEG, long edge ≤ 1280 px, ≤ 2 MB (`maxUploadBytes` from `/api/public/config`).
- Countdowns are cosmetic. The server (mock or real) decides lateness.

## Review Focus

1. **Tab closed or phone locked mid-step** (`docs/01` §6: "đóng tab rồi mở lại"). On return the buyer lands on the right step. An overdue issued step is recorded as `late` and re-issued with new params if attempts remain. Test: B2.2 `nextStep after deadline without frame records late and reissues`.
2. **Verdict timer while the page is closed.** A verdict "in 20–30 s" must still appear if the buyer closed the tab and the seller opens W-22 later. The store materializes verdicts lazily from `verdictReadyAt`, with no `setTimeout`. Test: B1.4 `verdict appears on read after readyAt with no timers`.
3. **Device clock skew** (phone clock minutes off). The countdown must use `deadlineAt - serverNow` plus the elapsed local monotonic time, never `Date.now()` against `deadlineAt`. Test: B5.1 `remainingMs ignores device clock offset`.
4. **iOS Safari stops the camera on backgrounding** (the track ends on `visibilitychange`). The capture screen restarts the stream, sets `cameraRestarted=true` and increments `hiddenCount`, instead of showing a frozen black preview. Test: B5.2 `track ended while hidden restarts and flags cameraRestarted`.
5. **Double tap on "Chụp" / "Bắt đầu chụp"** must not upload twice or start two challenges. Mutation buttons are disabled while pending, and the mock `nextStep` is idempotent. Test: B5.3 `capture button disabled while uploading` and B1.4 `nextStep twice returns same stepId and attempts unchanged` (E-04).

---

## 1. Folder structure (`apps/web`)

```
apps/web/
├─ index.html, vite.config.ts, tsconfig.json, eslint.config.js, components.json   # Vite + shadcn config
├─ public/mockServiceWorker.js    # MSW worker script (npx msw init), shipped in every build
├─ public/mock-assets/            # placeholder reference images (SVG/JPEG) for seeded SKUs
├─ e2e/                           # Playwright specs E-01, E-02, E-03, E-12 + config
└─ src/
   ├─ main.tsx                    # bootstrap: await enableMocking() then render the router
   ├─ app/                        # router (routes.tsx), providers (QueryClient), layouts, error boundary
   ├─ api/                        # the ONLY network code: client, endpoint registry, BFF types, case conversion, errors
   ├─ queries/                    # TanStack Query hooks + query keys, one file per domain (buyer, seller, public)
   ├─ features/
   │  ├─ common/                  # W-01 home, W-02 /demo
   │  ├─ buyer/                   # W-10 form, W-13 intro, W-14 capture, W-15 tracking, W-16 handoff QR
   │  └─ seller/                  # W-20 login, W-21 dashboard, W-22 queue, W-23 verdict, W-24 products
   ├─ camera/                     # framework-light camera module: stream, capture/encode, meta collector, capture reducer
   ├─ mocks/
   │  ├─ browser.ts               # setupWorker + enableMocking()
   │  ├─ handlers/                # MSW handlers per domain; thin: parse → store call → HttpResponse
   │  ├─ store/                   # pure mock backend: state shape, rules, generator, verdict builder, persistence
   │  ├─ fixtures/                # snake_case contract fixtures (verdicts, challenges) + seed SKUs
   │  └─ devpanel/                # floating dev panel: scenario, latency, clock skip, reset, per-endpoint mode
   ├─ components/ui/              # shadcn generated components (button, card, input, badge, dialog, progress, table, tabs, sonner)
   ├─ components/                 # shared app components: SignalBar, StatusBadge, LabelBadge, QrCode, Countdown
   └─ lib/                        # small pure helpers: time (server offset), env, format (vi-VN dates)
```

## 2. Route map

| Route | Screen | Main components | Queries / mutations | Endpoints |
|---|---|---|---|---|
| `/` | W-01 | `HomePage` | `usePublicConfig` | `GET /api/public/config` |
| `/demo` | W-02 | `DemoPage`, `QrCode` | `usePublicDemo`, `useDemoLogin` (quick login) | `GET /api/public/demo`, `POST /api/seller/auth/demo-login` |
| `/s/:shopSlug` | W-10, with W-16 when there is no camera | `RequestFormPage`, `ProductPicker`, `CameraGate` | `useShop`, `useShopProducts(q)`, `useCreateRequest` | `GET /api/public/shops/{shopSlug}`, `GET …/products?q=`, `POST /api/buyer/requests` |
| `/r/:requestCode` | W-15 (also exchanges `?t=`) | `TrackingPage`, `TrackingLinkCopy` (copy + "Lấy lại link theo dõi") | `useTrackExchange`, `useBuyerRequest` (polls 3 s while `buyerStatus === "under_review"`), `useRotateTrackingLink` | `POST /api/buyer/track/exchange`, `GET /api/buyer/requests/{code}`, `POST …/{code}/tracking-link` |
| `/r/:requestCode/capture` | W-13 → W-14 (`activeChallengeId === null` → W-13 "Bắt đầu chụp"; `lastChallengeStatus === "expired"` → "Phiên chụp đã hết hạn, còn N lượt") | `CaptureIntro`, `CaptureScreen`, `CameraGate` | `useBuyerRequest`, `useStartChallenge`, `useNextStep`, `useUploadFrame` | `POST …/requests/{code}/challenges`, `POST /api/buyer/challenges/{id}/next-step`, `POST /api/buyer/steps/{stepId}/frames` |
| (component, not a route) | W-16 | `HandoffQr` (QR of `location.href`; in-app browser hint) | — | — |
| `/seller/login` | W-20 | `LoginPage` | `useSellerLogin` | `POST /api/seller/auth/login` |
| `/seller` | W-21 | `DashboardPage`, `BatchAlertCard`, `QrCode` | `useSellerMe`, `useSellerStats`, `useBatchAlerts("new")`, `usePatchBatchAlert` | `GET /api/seller/me`, `GET /api/seller/stats`, `GET /api/seller/batch-alerts?status=new`, `PATCH /api/seller/batch-alerts/{id}`, `GET /api/seller/shop/qr.png` |
| `/seller/requests` | W-22 | `QueuePage`, `StatusFilter`, `RequestRow` | `useSellerRequests(status, cursor)` | `GET /api/seller/requests?status=&cursor=` |
| `/seller/requests/:id` | W-23 | `VerdictPage`, `StepFramesRow`, `SignalBar`, `HardRuleList`, `DecisionPanel` | `useSellerRequest(id)`, `useDecision`, `useRetryAnalysis` | `GET /api/seller/requests/{id}`, `POST …/{id}/decision`, `POST …/{id}/retry-analysis` |
| `/seller/products` | W-24 | `ProductsPage`, `ProductDialog`, `ReferenceImageGrid` | `useSellerProducts`, `useCreateProduct`, `usePatchProduct`, `useUploadReference`, `useDeleteReference` | `GET/POST /api/seller/products`, `PATCH …/{id}`, `POST …/{id}/images`, `DELETE …/{id}/images/{imageId}` |
| `/seller/*` guard | — | `SellerLayout` (redirects on 401 → `/seller/login`) | `useSellerMe` | — |
| `POST /api/seller/auth/logout` | from the `SellerLayout` menu | | `useSellerLogout` | |

## 3. API client design (Revision 2)

- **Spec → types:** `contracts/bff.openapi.yaml` is the only place path strings live. `pnpm contracts:gen` writes `contracts/generated/bff.ts` (`paths`, `components`), imported as `@refundguard/contracts/bff`. Contract-owned objects arrive as `components["schemas"]["verdict"]` etc., identical to `@refundguard/contracts/types`.
- **Client** (`src/api/client.ts`): `createClient<paths>({ baseUrl, credentials: "same-origin" })` from `openapi-fetch`, plus a middleware adding `X-Requested-With: rg-web` to non-GET requests. `unwrap()` throws `ApiError { status, code, message, details }`; a network failure or non-JSON error becomes `code: "NETWORK_ERROR"` (client-only).
- **Queries** call `unwrap(api.GET("/api/buyer/requests/{requestCode}", { params: { path: { requestCode } } }))`; drift between spec and code is a compile error.
- **Mode switch** (`src/api/mode.ts`): groups `public | buyer | seller`; `realGroups()` parses `VITE_API_REAL`; `groupOf(path)` by prefix. MSW handlers of a real group are not registered (requests bypass). All groups real → MSW not started.
- **DEV validation** (`src/api/devValidate.ts`): in DEV, ajv-validate `verdict`, next-step `params` and outgoing `meta` against `@refundguard/contracts/bundle.schema.json`; `console.error` on mismatch.
- **Errors:** `errorMessageVi(code)` in `src/api/errors.ts`; `retry: (n, e) => !(e instanceof ApiError && e.status < 500) && n < 2`; seller 401 → `/seller/login`.

## 4. Mock architecture

### 4.1 Store shape (`src/mocks/store/state.ts`)

```ts
interface MockState {
  version: 1;
  settings: { scenario: Scenario; checkLatencyMs: [number, number]; verdictLatencyMs: [number, number]; clockOffsetMs: number };
  sellers: SellerRec[];        // {id, shopName, shopSlug, email, password}
  products: ProductRec[];      // {id, sellerId, sku, name, description, isActive, referenceSource|null, images: {id, url, phashHex}[]}
  requests: RequestRec[];      // docs/03 refund_requests columns (camelCase) + trackingToken (plain, mock only) + verdictReadyAt|null + analysisFailCount
  challenges: ChallengeRec[];  // docs/03 challenges + seed
  steps: StepRec[];            // docs/03 challenge_steps (params snake_case per contract StepParams)
  frames: FrameRec[];          // docs/03 frames; imageUrl = object URL key into an in-memory blob map (not persisted)
  verdicts: VerdictRec[];      // {id, requestId, challengeId, payload: Verdict (snake_case, contract-valid)}
  batchAlerts: BatchAlertRec[];
  rateLog: { ip: string; email: string; at: number }[];   // BR-02 (mock "ip" = constant "mock-ip")
  sessions: { buyerRequestIds: string[]; sellerId: string | null };  // stands in for the rg_buyer / rg_seller cookies
}
type Scenario = "all_pass" | "wrong_code_twice" | "late_frame" | "service_busy_once" | "duplicate" | "no_reference" | "analysis_failed" | "batch_alert";
```

- Every rule is a pure function `(state, input, now) => { state, result } | MockError`, kept in `src/mocks/store/rules/*.ts`. `MockError` is `{ status, code, message, details }`.
- `src/mocks/store/index.ts` holds the singleton. It loads from `localStorage["rg.mockState"]`, saves after each mutation, and exposes `getState`, `dispatch` and `reset()`.
- Frame images are kept as Blobs in a non-persisted `Map`. After a reload, seller W-23 shows the placeholder `public/mock-assets/frame-missing.svg`.

### 4.2 Handler table

| Endpoint | Behavior | State transitions | Errors |
|---|---|---|---|
| `GET /api/health` | `{status:"ok"}` | — | — |
| `GET /api/public/config` | `{demoMode:true, maxUploadBytes:2097152}` | — | — |
| `GET /api/public/shops/{slug}` | Shop lookup | — | 404 `NOT_FOUND` |
| `GET /api/public/shops/{slug}/products?q=` | Active SKUs; `q` matches name or SKU, case- and diacritic-insensitive; `thumbnailUrl` is the first image or null | — | 404 |
| `GET /api/public/demo` | `PublicDemo` (G2) | — | — |
| `POST /api/buyer/requests` | Validate BR-03 (order code 3–40 chars, trimmed and upper-cased; email lower-cased); BR-02 per-email only; BR-06 open-set check; code `HS-` + 6 chars from `[A-HJ-NP-Z2-9]`; add to session | → `draft` | 400 `VALIDATION_FAILED` (`details.fields`), 409 `REQUEST_ALREADY_OPEN` (`details.requestCode`), 429 `RATE_LIMITED` (`details.retryAfterS`) |
| `POST /api/buyer/track/exchange` | Token matches → add request to session | — | 404 `NOT_FOUND`, 403 `FORBIDDEN` |
| `POST /api/buyer/requests/{code}/tracking-link` | Session owns request → new token → `{trackingUrl}` | token rotated | 401, 403 |
| `GET /api/buyer/requests/{code}` | Run lazy `tick(now)` (idle expiry, verdict materialization); return `BuyerRequest` with `buyerStatus` + `lastChallengeStatus` (never score, signals or label) | maybe `capturing`→(challenge `expired`); `analyzing`→`awaiting_review`/`analysis_failed` | 401 `UNAUTHENTICATED`, 403 `FORBIDDEN` |
| `POST /api/buyer/requests/{code}/challenges` | Allowed only when `activeChallengeId` is null (G10) and status is `draft`, `reshoot_requested`, or `capturing` after expiry; `challengeCount < 3`; generate via `generateChallenge` | request → `capturing`; challenge `active`; steps `pending` | 409 `NO_ATTEMPTS_LEFT`, 409 `INVALID_STATE` |
| `POST /api/buyer/challenges/{id}/next-step` | Lazy expiry. Current step `issued` and not past deadline+grace → return it unchanged (idempotent). Issued and overdue with no frame → record a `late` frame, then reissue (new params) or fail and advance. Otherwise issue the next `pending` step (`attempts+1`, `issuedAt=now`, `deadlineAt=now+limit`). Response carries `serverNow` | step `pending`→`issued`; `issued`→`issued` (new params); `issued`→`failed` | 409 `INVALID_STATE` (challenge completed), 410 `CHALLENGE_EXPIRED` |
| `POST /api/buyer/steps/{stepId}/frames` | Validate JPEG and ≤ 2 MB; validate `meta` (snake_case CaptureMeta) with ajv → 400 `VALIDATION_FAILED`, nothing stored, attempt not counted (G14). `now > deadlineAt + 3 s` → late. Else wait for check latency, then outcome from `decideMockOutcome(scenario, step, attempt)`. `service_busy` → `unclear` and `attempts-1`. `pass` → `passed`; non-pass at attempts=2 → `failed`; `next` ∈ `retry\|next_step\|challenge_completed`. Last step done → challenge `completed`, request `analyzing`, `verdictReadyAt = now + rand(verdictLatency)`. Stores a fake phash for the duplicate scenario | frame inserted; step/challenge/request transitions as described | 413 `PAYLOAD_TOO_LARGE`, 415 `UNSUPPORTED_MEDIA`, 422 `STEP_DEADLINE_EXCEEDED` (`details` = the `late` result), 409 `INVALID_STATE` (step not issued), 410 `CHALLENGE_EXPIRED` |
| `POST /api/seller/auth/login` | Email and password match a seeded seller → `session.sellerId` | — | 401 `UNAUTHENTICATED`, 400 |
| `POST /api/seller/auth/demo-login` | Log in as the seeded seller | — | — |
| `POST /api/seller/auth/logout` | Clear `sellerId` → 204 | — | — |
| `GET /api/seller/stats` | `byStatus` for all 8 statuses + `openBatchAlerts` | — | 401 |
| `GET /api/seller/me` | `{sellerId, shopName, shopSlug, shopUrl}` | — | 401 |
| `GET /api/seller/shop/qr.png` | PNG generated with `qrcode` `toDataURL` → Blob | — | 401 |
| `GET/POST/PATCH /api/seller/products…` | CRUD returning `SellerProduct` (with `isActive`); unique (seller, sku) | — | 400, 409 `ALREADY_EXISTS` (`details.field:"sku"`), 404 |
| `POST …/products/{id}/images` | JPEG ≤ 5 MB → object URL; first image after a request exists for this SKU → `referenceSource=post_claim`, else `pre_upload` | — | 413, 415 |
| `DELETE …/images/{imageId}` | Remove → 204 | — | 404 |
| `GET /api/seller/requests?status=&cursor=` | Lazy `tick`; filter; newest first; page size 20; `cursor` = last id | — | 401 |
| `GET /api/seller/requests/{id}` | Detail incl. `verdict` (snake_case, unchanged), frames with `frameId` + blob URL from IndexedDB, nullable `batchAlert`, `canReshoot = status==="awaiting_review" && challengeCount < 3` | — | 401, 403, 404 |
| `POST …/{id}/decision` | `accept`→`accepted`; `reject`→`rejected`; `reshoot` → requires `canReshoot` → `reshoot_requested`; stores `decision`, `decisionNote`, `decidedAt` | as listed | 409 `INVALID_STATE`, 409 `NO_ATTEMPTS_LEFT` |
| `POST …/{id}/retry-analysis` | Only from `analysis_failed` → `analyzing` with a new `verdictReadyAt`; returns `{status:"analyzing"}` | `analysis_failed`→`analyzing` | 409 `INVALID_STATE` |
| `GET /api/seller/batch-alerts?status=` | List | — | 401 |
| `PATCH /api/seller/batch-alerts/{id}` | `confirmed\|dismissed` → `BatchAlert` | alert status | 400, 404 |

Verdict materialization (`buildVerdict(state, request, scenario)` in `src/mocks/store/verdict.ts`):
- **Picks a fixture:**
  - `accept.json` for `all_pass`;
  - `review-code-step-failed.json` when step 0 is `failed` (hard rule `code_step_failed`, label `review`);
  - `reject-duplicate.json` for `duplicate` (`duplicate_across_requests`, `reject`);
  - `low-confidence.json` when the product has no images (`reference_match` `skipped`, `low_confidence:true`).
- **Then patches only identifiers:** `request_id`, and `frame_refs` remapped to real mock `frame_id`s. Never `score`, `value`s or `label`.
- **`analysis_failed` scenario:** a flag — materialization yields `analysis_failed`; `retry-analysis` succeeds with `accept.json`.
- **`batch_alert` scenario:** seed adds 3 `awaiting_review` requests on `MUG-01` with distinct order codes, `defect_type: crack_broken`, and one `new` batch alert.

### 4.3 Time, latency, scenarios

- **Time:** `mockNow() = Date.now() + settings.clockOffsetMs`. Rules take `now` as an argument and never call `Date.now()`. The dev panel has "+1 phút", "+16 phút" (E-05) and "Đặt lại giờ".
- **Latency:** `await delay(randomBetween(settings.checkLatencyMs))` in the frames handler (default `[2000, 3000]`). The verdict delay is data (`verdictReadyAt`, default `[20000, 30000]`), not a timer. Both are editable in the dev panel and via `?latency=fast` (`[300, 500]` / `[2000, 3000]`, used by Playwright).
- **Scenario:** `?scenario=<Scenario>` on any URL sets `settings.scenario` (persisted). Also selectable in the dev panel.

  `decideMockOutcome(scenario, step, attemptNo, globalCheckCount)` returns:
  - `wrong_code_twice`: `fail` + `code_mismatch` on both attempts of step 0;
  - `late_frame`: step 1 attempt 1 is handled as if received at `deadlineAt + 4 s`, giving a 422 (E-03 without real waiting);
  - `service_busy_once`: the first check of the challenge → `unclear` + `service_busy`, attempt not counted (E-10);
  - everything else: `pass` with hint `null`.

  The `duplicate` scenario only affects the verdict. Each scenario's mock frame outcomes carry realistic `hint_vi` from the `docs/05` §3.3 table (`src/mocks/store/hints.ts`).
- **Reset:** `reset()` restores `seed()`, clears the blob map and keeps the scenario. It is available as a dev-panel button and as `/demo` → "Đặt lại dữ liệu demo". `?reset=1` resets on boot.

### 4.4 MSW in production builds

- `public/mockServiceWorker.js` is committed (`msw init public --save`), so Vite copies it into `dist/` and Caddy's `file_server` serves it at `/mockServiceWorker.js`.
- `src/main.tsx`: `await enableMocking(); createRoot(…).render(…)`. `enableMocking()` dynamically imports `src/mocks/browser.ts` only when `import.meta.env.VITE_API_MODE === "mock"` or some override is mock, so a real build tree-shakes MSW out. It calls `worker.start({ onUnhandledRequest: "bypass", serviceWorker: { url: "/mockServiceWorker.js" }, quiet: import.meta.env.PROD })`.
- Service workers need HTTPS or localhost; Caddy provides HTTPS. Images, assets and the Vite HMR socket are bypassed.
- The dev panel (`src/mocks/devpanel/DevPanel.tsx`) mounts only when mocking is enabled. Toggle with the floating "⚙" button.

## 5. Camera module (B5)

**Capture reducer** (`src/camera/captureMachine.ts`, a pure `useReducer`):

```
idle ─START→ permission ─granted→ live ─CAPTURE→ capturing ─encoded→ uploading ─200→ result
permission ─denied/no videoinput→ unavailable  (renders W-16)
uploading ─422 late→ result(late) ;  ─5xx/NETWORK→ live (toast, no attempt counted client-side)
result ─next="retry"→ (call next-step) → live   ─next="next_step"→ (call next-step) → live
result ─next="challenge_completed"→ done  (navigate to /r/:code with "Đã gửi")
live ─STREAM_ENDED→ permission (restart; meta.cameraRestarted = true)
```

States: `idle | permission | live | capturing | uploading | result | unavailable | done`. Events are typed as a union.

**Stream** (`src/camera/stream.ts`):
- `openRearCamera(): Promise<MediaStream>` calls `getUserMedia({ video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } }, audio: false })`.
- `detectCameraSupport(): Promise<"ok" | "no_api" | "no_device" | "denied">` uses `mediaDevices` presence, `enumerateDevices()` (any `videoinput`), and the `NotAllowedError` / `NotFoundError` names.
- `isInAppBrowser(ua)` matches `/FBAN|FBAV|Instagram|Line\/|Zalo|GSA\/|Gmail/i`; when it matches, W-16 shows "Mở bằng Safari/Chrome".

**Meta collector** (`src/camera/metaCollector.ts`): `createMetaCollector(track: MediaStreamTrack)` returns `{ markStepShown(), onRestart(), snapshot(): CaptureMetaView, dispose() }`.
- Counts `document.visibilitychange` to `hidden` per step; the count resets on `markStepShown()`.
- `cameraLabel = track.label` (iOS may give `""`).
- `facingMode` is `getSettings().facingMode`, mapped to `environment|user|unknown`.
- `trackWidth` / `trackHeight` come from `getSettings()`.
- `deviceIsMobile = navigator.userAgentData?.mobile ?? /Android|iPhone|iPad/i.test(ua)`.
- `capturedAtClient` / `stepShownAtClient` are `new Date().toISOString()`.
- `userAgent = navigator.userAgent`.

**Encoding** (`src/camera/encode.ts`): `captureJpeg(video: HTMLVideoElement, maxEdge = 1280, maxBytes = 2_097_152): Promise<Blob>`.
- Draws to a canvas scaled so the long edge is ≤ 1280.
- Calls `toBlob("image/jpeg", q)` starting at q = 0.85 and stepping down 0.1 to 0.5 until `size ≤ maxBytes`; throws `CaptureTooLargeError` after that.
- Upload is `FormData { image: Blob("frame.jpg"), meta: JSON.stringify(snapshot) }`.

**Countdown** (`src/lib/time.ts`):
- `createServerClock(serverNowIso: string, receivedAtPerf = performance.now())` returns `{ now(): number }`, where `now()` is serverNow + (performance.now() − receivedAtPerf).
- `remainingMs(deadlineAtIso, clock) = max(0, Date.parse(deadlineAt) − clock.now())`.
- `<Countdown>` renders `mm:ss`, turns red at ≤ 5 s, and stays at 0. It never blocks the capture button: the server decides.

**iOS Safari / Android Chrome pitfalls** (each has a home in code):
- **iOS video element:** `<video playsInline muted autoPlay>` is required; call `video.play()` after `srcObject`. Before capture, wait for `loadedmetadata` and `videoWidth > 0`.
- **iOS permission:** the permission prompt reappears on each page load. Start the camera only from the W-13 user gesture "Bắt đầu chụp".
- **iOS backgrounding:** the track ends when the app is backgrounded. Listen for `track.onended` and `visibilitychange` → `visible`, then restart.
- **iOS `cameraLabel`:** empty before permission and sometimes after; meta allows `""`.
- **Android lens choice:** multiple rear lenses. `facingMode: environment` may pick an ultra-wide; accept it (no device picker in MVP).
- **Android stream release:** stop all tracks on unmount and on route change, or the camera LED stays on and the next `getUserMedia` fails with `NotReadableError`. Map that error to a retry toast, not W-16.
- **Canvas memory:** reuse one canvas per screen (large canvases leak on Safari). Revoke object URLs after preview.
- **Rule 7:** a lint rule bans `type="file"` in buyer and camera code (ESLint `no-restricted-syntax` on a JSXAttribute with value `file` under those globs).

## 6. Seller W-23 data mapping (`GET /api/seller/requests/{id}` → UI)

| UI element | Field(s) |
|---|---|
| Buyer input + "Chưa xác minh" badge | `orderCode`, `buyerEmail`, `buyerInputVerified` (always `false`; badge when false) |
| Product + reference images | `product.name/sku/description`, `product.referenceImages[].url`, `product.referenceSource` (`post_claim` → badge "Ảnh chuẩn up sau khiếu nại") |
| Per-step rows (buyer frames beside reference) | `challenges[]` (latest `attemptNo` expanded, older ones collapsed) → `steps[].{index, kind, status}` → `frames[].{frameId, attemptNo, url, outcome, params, issuedAt, receivedAt}`; references shown in a sticky side column |
| Overall label + score | `verdict.label` → "Gợi ý chấp nhận / Gợi ý xem kỹ / Gợi ý từ chối"; `verdict.score`; `verdict.low_confidence` → badge "Độ tin cậy thấp" |
| 6 signal bars | `verdict.signals[]` `{key, value, weight, status, evidence_vi, frame_refs}` (`frame_refs` → `frameId`); `status:"skipped"` renders grey "Không áp dụng"; Vietnamese names keyed by `SignalKey` in `src/features/seller/signalLabels.ts` |
| Weakest signal highlight | `verdict.weakest_signal` (match on `signals[].key`) |
| Hard rules | `verdict.hard_rules[].{code, message_vi}` |
| Defect | `verdict.defect.{type, location_vi, description_vi}`; buyer `description`, `reason` |
| Summary + editable message | `verdict.summary_vi`; message textarea prefilled from `verdict.messages.to_buyer_accept_vi / to_buyer_reshoot_vi / to_buyer_reject_vi` by the chosen action; `verdict.messages.to_seller_vi` shown as a hint |
| Actions | "Chấp nhận" / "Yêu cầu chụp lại" (rendered only if `canReshoot`, BR-13) / "Từ chối" → `POST …/decision {decision, messageToBuyer}`; status `analysis_failed` → "Phân tích lại" → `retry-analysis`; status `analyzing` → spinner + poll 3 s |
| Batch alert flag | `batchAlert: BatchAlert | null` (G6) — label "Có thể lỗi theo lô · N hồ sơ/7 ngày" |

## 7. Task breakdown

> **Revision 2:** Slice 1 = B1.1–B1.5 (lean) + B2.1–B2.3; Slice 2 = B5.1–B5.3; Slice 3 = B4.1, B3.1–B3.2, B4.2–B4.4, B5.4 reduced to E-01. B1.2 files: `src/api/{client.ts, errors.ts, mode.ts, devValidate.ts}`; tests `adds X-Requested-With only on mutations`, `throws ApiError with envelope code/details`, `non-JSON error becomes NETWORK_ERROR`, `realGroups parses VITE_API_REAL`. B1.4 drops the per-IP limit and the 3-try `analysis_failed` counter, and adds `nextStep on completed challenge is INVALID_STATE`, `nextStep on expired challenge is CHALLENGE_EXPIRED`, `activeChallengeId null after expiry and in reshoot_requested`, `invalid meta is VALIDATION_FAILED and attempt not counted`, `buyerStatus mapping`, `buildVerdict patches only request_id and frame_refs`. B2.3 edits `infra/caddy/Dockerfile` directly. Component tests: only B2.2 `never renders score or label` and B3.2 `reshoot hidden when canReshoot false`.

Every task: TDD where there is logic (failing Vitest first, run, implement, pass), `pnpm --filter web lint && pnpm --filter web typecheck && pnpm --filter web test` green, one Conventional Commit, branch `feat/B<n>-…`. Steps per task: 1. write the listed failing tests, 2. run (FAIL), 3. implement the listed signatures, 4. run (PASS), 5. commit.

### B1 — App shell, client, mock store core (≈ 15 h)

**B1.1 Scaffold** (2 h)
- **Files:** `apps/web/{package.json, vite.config.ts, tsconfig.json, eslint.config.js, index.html, components.json}`, `src/main.tsx`, `src/app/{routes.tsx, providers.tsx, AppLayout.tsx}`, `src/components/ui/*` (shadcn: button, card, input, textarea, label, badge, dialog, progress, table, tabs, select, sonner), `src/lib/env.ts`.
- **Setup:** the Vite proxy sends `/api` to `:3000`. ESLint carries the no-`fetch` and no-`type="file"` rules.
- **Acceptance:** `pnpm --filter web dev` renders the placeholder routes from §2. `pnpm --filter web build` passes. A deliberate `fetch(` in a feature file fails lint.

**B1.2 API client + types** (3 h)
- **Files:** `src/api/{endpoints.ts, client.ts, errors.ts, case.ts, types.ts, index.ts, mode.ts}`.
- **Tests** (`src/api/*.test.ts`, mocked `fetch`):
  - `adds X-Requested-With only on mutations`;
  - `throws ApiError with envelope code/details`;
  - `non-JSON error becomes NETWORK_ERROR`;
  - `toCamelDeep keeps enum values` (`{hint_code:"code_unreadable"}` → `{hintCode:"code_unreadable"}`);
  - `modeFor precedence localStorage > VITE_API_REAL > VITE_API_MODE`;
  - type test `VerdictView["signals"][number]["evidenceVi"] is string`.
- **Acceptance:** all tests pass. `api.*` wrappers exist for all 25 registry entries.

**B1.3 Mock store: state, seed, persistence, generator** (4 h)
- **Files:** `src/mocks/store/{state.ts, seed.ts, persist.ts, index.ts, generator.ts, rng.ts}`, `src/mocks/fixtures/{seed-products.ts, challenges/*.json}`, `public/mock-assets/{mug-01-1.svg, …, frame-missing.svg}`.
- **Seed:** 1 seller `demo@refundguard.local` / `demo1234`, shop `demo-shop`; 5 SKUs `MUG-01` Cốc sứ trắng 350ml, `CASE-02` Ốp điện thoại, `TSHIRT-03` Áo thun, `EARBUD-04` Tai nghe, `GIFTBOX-05` Hộp quà nhiều món, each with 3 placeholder images; plus `NOREF-06` Bình giữ nhiệt with no images (`low_confidence`).
- **Interfaces:** `generateChallenge(reason: RefundReason, rng: Rng): Challenge` (contract type, snake_case); `stepVariant(step: ChallengeStep, rng: Rng): ChallengeStep`; `createRng(seed?: string): Rng` (seeded in tests, `crypto.getRandomValues` otherwise).
- **Tests:**
  - `step 0 is code_with_product`;
  - `steps 1-3 are a permutation of the reason pool` for all 4 reasons;
  - `code matches ^[ACDEFHJKMNPRTUVWXY34679]{4}$`;
  - `fingers unique within challenge`;
  - `time limits 60/30/20`;
  - `variant changes code/fingers/side and keeps kind`;
  - `every generated challenge validates against bundle#/$defs/challenge` (ajv via `@refundguard/contracts/bundle.schema.json` + ajv-formats, `strictTuples:false`);
  - `persist round-trips and reset() restores seed`.
- **Acceptance:** all tests pass.

**B1.4 Mock store rules: requests, challenges, steps, frames, verdict** (4 h)
- **Files:** `src/mocks/store/rules/{requests.ts, challenges.ts, steps.ts, frames.ts, seller.ts, tick.ts}`, `src/mocks/store/{verdict.ts, hints.ts, scenario.ts}`, `src/mocks/fixtures/verdicts/{accept.json, review-code-step-failed.json, reject-duplicate.json, low-confidence.json}`.
- **Tests** (`rules/*.test.ts`, fixed `now`):
  - `createRequest normalizes order code` (`" demo-001 "` → `"DEMO-001"`);
  - `REQUEST_ALREADY_OPEN returns open code` (BR-06, E-09);
  - `6th request per email per hour is RATE_LIMITED with retryAfterS`;
  - `31st per ip is RATE_LIMITED`;
  - `nextStep twice returns same stepId and attempts unchanged` (E-04);
  - `cannot issue step 1 while step 0 issued`;
  - `frame at deadline+3000ms accepted, at +3001ms late 422` (BR-07);
  - `second non-pass fails step and next is next_step` (BR-08, E-02);
  - `attempt 2 has new params`;
  - `service_busy does not consume attempt` (E-10);
  - `nextStep after deadline without frame records late and reissues` (Review Focus 1);
  - `idle 15 min expires challenge, new challenge allowed, 4th challenge NO_ATTEMPTS_LEFT` (BR-09, E-05);
  - `last step completes challenge and sets analyzing` (BR-10);
  - `verdict appears on read after readyAt with no timers` (Review Focus 2);
  - `analysis_failed after 3 tries, retry-analysis returns to analyzing`;
  - `reshoot only when challengeCount < 3` (BR-13, E-06);
  - `code_step_failed verdict label is never accept` (docs/01 §7);
  - `all verdict fixtures validate against bundle#/$defs/verdict`.
- **Acceptance:** all tests pass.

**B1.5 MSW handlers + bootstrap + dev panel** (2 h)
- **Files:** `src/mocks/browser.ts`, `src/mocks/handlers/{public.ts, buyer.ts, seller.ts, index.ts}`, `src/mocks/devpanel/DevPanel.tsx`, `public/mockServiceWorker.js`, `src/main.tsx`.
- **Tests:** `handlers.test.ts` with `msw/node` `setupServer`, calling through the real client:
  - `create → start → nextStep → frame happy path returns docs/04 shapes`;
  - `real override passes through` (asserts the server was not hit).
- **Acceptance:** E2E smoke `pnpm --filter web build && pnpm --filter web preview`, then the network tab shows `/api/public/config` served by the service worker.

### B2 — Buyer form, tracking, handoff (≈ 7 h)

**B2.1 W-10 form + W-16 handoff** (3 h)
- **Files:** `src/features/buyer/{RequestFormPage.tsx, ProductPicker.tsx, HandoffQr.tsx, CameraGate.tsx}`, `src/components/QrCode.tsx`, `src/queries/public.ts`, `src/queries/buyer.ts`.
- **Behavior:**
  - Reason labels per BR-05: Hàng lỗi/hư hỏng, Giao sai hàng, Thiếu hàng/phụ kiện, Không đúng mô tả.
  - Description counter up to 500.
  - `CameraGate` runs `detectCameraSupport` on mount (B5.1 provides it). On a desktop without a `videoinput` it shows `HandoffQr` before the form (E-12).
- **Tests:**
  - `REQUEST_ALREADY_OPEN shows link to /r/{code}`;
  - `RATE_LIMITED shows retry minutes`;
  - `no camera renders handoff QR of location.href`.
- **Acceptance:** a request is created on a phone from the demo QR (B2 gate).

**B2.2 W-15 tracking + exchange** (2 h)
- **Files:** `src/features/buyer/{TrackingPage.tsx, TrackingLinkCopy.tsx, statusCopy.ts}`.
- **Behavior:** `?t=` → exchange, then `replace` the URL without `t`. Vietnamese copy per status, e.g. `reshoot_requested` → "Người bán yêu cầu chụp lại" + `sellerMessage` + "Bắt đầu chụp". Polls 3 s while `analyzing`.
- **Tests:**
  - `exchange then strips token from URL`;
  - `never renders score or label`.
- **Acceptance:** the tracking link is shown once after creation, with a copy button.

**B2.3 Mock deploy path** (2 h)
- **Files:** `apps/web/.env.mock`, `apps/web/.env.real`, `apps/web/package.json` scripts `build:mock`, `build:real`; proposal file `infra/caddy/README-web-mock.md` (C owns `infra/`; see §9).
- **Acceptance:** `https://{staging}/s/demo-shop` opens on a phone and the dev panel works over HTTPS (M0/M1 for B).

### B5 — Capture (critical path, ≈ 12 h, done by 29/11)

**B5.1 Camera primitives** (3 h)
- **Files:** `src/camera/{stream.ts, encode.ts, metaCollector.ts}`, `src/lib/time.ts`, `src/components/Countdown.tsx`.
- **Tests** (jsdom with fake track and fake canvas):
  - `captureJpeg scales 4032x3024 to 1280x960`;
  - `lowers quality until under maxBytes`;
  - `hiddenCount counts hidden transitions since markStepShown`;
  - `facingMode maps unknown`;
  - `remainingMs ignores device clock offset` (Review Focus 3: device `Date.now` +5 min, same result);
  - `countdown clamps at 0`;
  - `detectCameraSupport returns no_device / denied`.
- **Acceptance:** all tests pass.

**B5.2 Capture reducer + W-13 intro** (3 h)
- **Files:** `src/camera/captureMachine.ts`, `src/features/buyer/CaptureIntro.tsx`.
- **Behavior:** the intro shows the step count, "chuẩn bị giấy + bút", and the "Bắt đầu chụp" gesture.
- **Tests:**
  - every transition in §5;
  - `track ended while hidden restarts and flags cameraRestarted` (Review Focus 4);
  - `422 late goes to result late`;
  - `retry requires next-step before live`.
- **Acceptance:** all tests pass.

**B5.3 W-14 capture screen** (4 h)
- **Files:** `src/features/buyer/{CaptureScreen.tsx, StepInstruction.tsx, ResultPanel.tsx}`, `src/queries/buyer.ts` (`useStartChallenge`, `useNextStep`, `useUploadFrame`).
- **Behavior:**
  - Result copy: Đạt / Chưa đạt / Chưa rõ / Quá hạn, plus `hintVi`.
  - "Chụp lại (lần 2)" with the NEW `instructionVi` after `next-step`.
  - Resume: on mount, `next-step` returns the current issued step (idempotent), so reloads land correctly.
- **Tests:**
  - `capture button disabled while uploading` (Review Focus 5);
  - `renders new code on attempt 2`;
  - `challenge_completed navigates to tracking`.
- **Acceptance:** 4 steps complete on iPhone Safari and Android Chrome over HTTPS in mock mode. No gallery path exists. `hiddenCount` is correct after switching apps (B5 gate).

**B5.4 Playwright E-01/E-02/E-03/E-12** (2 h)
- **Files:** `e2e/{playwright.config.ts, buyer.spec.ts, nocamera.spec.ts}`.
- **Acceptance:** see §8; CI job `web-e2e`.

### B3 — Verdict page W-23 (≈ 6 h)

**B3.1 Read-only verdict view** (3 h)
- **Files:** `src/features/seller/{VerdictPage.tsx, StepFramesRow.tsx, HardRuleList.tsx, signalLabels.ts}`, `src/components/{SignalBar.tsx, LabelBadge.tsx}`, `src/queries/seller.ts`.
- **Tests:**
  - `weakest signal highlighted`;
  - `skipped signal grey`;
  - `low_confidence badge`;
  - `Chưa xác minh badge`;
  - `label copy uses Gợi ý …`.
- **Acceptance:** all 4 verdict fixtures render.

**B3.2 Decisions** (3 h)
- **Files:** `src/features/seller/DecisionPanel.tsx`.
- **Tests:**
  - `reshoot hidden when canReshoot false`;
  - `message prefilled per action and editable`;
  - `analysis_failed shows Phân tích lại`.
- **Acceptance:** a request reaches a final state; `canReshoot` is correct (B3 gate, E-06).

### B4 — Seller shell & management (≈ 8 h)

**B4.1 W-20 login + seller guard + W-02 quick login** (2 h)
- **Files:** `src/features/seller/{LoginPage.tsx, SellerLayout.tsx}`, `src/features/common/{HomePage.tsx, DemoPage.tsx}`.
- **Acceptance:** demo login works; `/demo` shows everything in `docs/08` §6 when `demoMode` (B1 gate).

**B4.2 W-22 queue** (2 h)
- **Files:** `src/features/seller/{QueuePage.tsx, RequestRow.tsx, StatusFilter.tsx}`.
- **Acceptance:** the status filter works; flags appear (batch, hard rules, low confidence) (B4 gate).

**B4.3 W-21 dashboard + batch alert card** (2 h)
- **Files:** `src/features/seller/{DashboardPage.tsx, BatchAlertCard.tsx}`.
- **Acceptance:** the `batch_alert` scenario shows the card; confirm/dismiss persists.

**B4.4 W-24 products** (2 h)
- **Files:** `src/features/seller/{ProductsPage.tsx, ProductDialog.tsx, ReferenceImageGrid.tsx}`.
- **Acceptance:** create SKU + upload references (file input allowed here); `isActive` toggle hides the SKU from W-10.

**Total ≈ 48 h.**

## 8. Testing plan

- **Vitest** (`pnpm --filter web test`):
  - all rules in B1.3/B1.4;
  - client and case in B1.2;
  - camera primitives and countdown in B5.1;
  - reducer in B5.2;
  - component tests for B2/B3.

  Store tests are pure (no MSW, fixed `now`). One `handlers.test.ts` exercises MSW end to end with `msw/node`.
- **Playwright** (`e2e/playwright.config.ts`, Chromium, `launchOptions.args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"]`, `baseURL` = `vite preview` of the `build:mock` output with `?latency=fast&reset=1`):
  - **E-01:** create `damaged` on `MUG-01` → 4 steps pass → wait for "Đã gửi" → seller login → W-22 → row shows "Gợi ý chấp nhận".
  - **E-02:** `?scenario=wrong_code_twice` → step 0 fails twice → still proceeds to step 1 → seller sees hard rule `code_step_failed`, label not "Gợi ý chấp nhận".
  - **E-03:** `?scenario=late_frame` → step 1 shows "Quá hạn" → retry with a different instruction text.
  - **E-12** (separate project, no fake-device args): `addInitScript` stubs `enumerateDevices` to return `[]` → `/s/demo-shop` shows the QR handoff.
- **Manual device checklist** (run on the staging mock build, then again on the real API):
  - [ ] iPhone Safari (iOS 17+): permission prompt, rear camera, 4 steps < 4 min, app-switch increments `hiddenCount` (verify in dev panel "Last CaptureMeta"), lock/unlock restarts the camera.
  - [ ] iPhone in the Gmail in-app browser: hint "Mở bằng Safari/Chrome" when the camera fails.
  - [ ] Android Chrome (mid-range, 4G): upload time per frame < 2 s on top of the mock latency; no `NotReadableError` after going back and starting again.
  - [ ] Laptop without camera (Chrome): W-16 QR, scan it, continue on the phone.
  - [ ] Laptop with webcam: allowed, `deviceIsMobile=false`.
  - [ ] Grep the build: `grep -r 'type="file"' dist/assets` finds hits only in seller chunks.

## 9. Deploying the mock build

- **Build:** `pnpm --filter web build:mock`, which is `vite build --mode mock`, with `.env.mock`: `VITE_API_MODE=mock`, `VITE_API_REAL=` (empty). The output `apps/web/dist/` includes `mockServiceWorker.js`.
- **Caddy:** the `docs/06` §4 Caddyfile already serves `dist` with `try_files {path} /index.html` and sends `Permissions-Policy: camera=(self)`. Static `/mockServiceWorker.js` is matched by `file_server` before the SPA fallback. No Caddy change is needed.
- **Image:** the Caddy Dockerfile runs `pnpm --filter web build`. Proposal for C: add `ARG WEB_BUILD=build` → `pnpm --filter web $WEB_BUILD`, and pass `WEB_BUILD=build:mock` for the staging image. Until C2 runs, `/api/*` never reaches the network in mock mode, so a missing `bff` only matters for passthrough endpoints. I will propose this to C in `infra/caddy/README-web-mock.md`, not edit `infra/` myself.
- **Fallback if the image change is late:** `pnpm --filter web build:mock && scp -r apps/web/dist ec2:/opt/refundguard/web-mock` and a temporary `handle_path /mock/*` block. Ask C; requires `base: "/mock/"` (a `VITE_BASE` env).

## 10. Switch-over plan

Order follows C2/C3 delivery (docs/07). Each step: set `VITE_API_REAL=<ids>` on staging (or the dev-panel override on one phone first), run the matching E-scenario, then add the ids to `.env.real` defaults.

1. `health`, `publicConfig`, `publicShop`, `publicProducts` (C2 catalog). Verify W-10 lists the seeded real SKUs.
2. `createRequest`, `trackExchange`, `buyerRequest` (C2). Verify E-09; the cookie `rg_buyer` is set (DevTools).
3. `startChallenge`, `nextStep`, `uploadFrame` (C2 session + C3 sync check). **Must be done before the A6 capture on 30/11 morning.** Verify E-01 steps, E-03 (real clock: wait), E-04, E-10.

   These three move together, because the mock and the real backend do not share state: a mixed configuration breaks the flow. The handlers enforce this by grouping ids in `endpointGroups` in `mode.ts`.
4. Seller auth + products (C2). Verify W-24 upload.
5. Seller requests, decision, retry-analysis, batch alerts (C3). Verify E-01 seller half, E-06, E-07, E-11.

**Verification of real responses in dev:** `src/api/devValidate.ts` runs only when `import.meta.env.DEV` and the endpoint is real. For the endpoints embedding contract payloads (`sellerRequest.verdict`, frame `meta` echo), it converts to snake_case and validates with ajv against `bundle#/$defs/verdict`. For other endpoints it checks that the keys equal the `docs/04` key set (a per-endpoint `expectedKeys` list in `endpoints.ts`). Mismatches `console.error` with the endpoint id. Add a Playwright project `real-smoke` (E-01 against staging) once step 3 lands.

## 11. Contract gaps — resolved in `docs/contracts-gaps-g1-g15` (Revision 2)

- G1 ✅ `contracts/bff.openapi.yaml` + generated `contracts/generated/bff.ts`; CI `contracts:check` covers it.
- G2 ✅ `PublicDemo` shape; `POST /api/seller/auth/demo-login` (404 unless `DEMO_MODE`).
- G3 ✅ `POST /api/buyer/requests/{code}/tracking-link`; web keeps `trackingUrl` in `localStorage`.
- G4 ✅ `GET /api/seller/stats`.
- G5 ✅ `isActive` on `SellerProduct`.
- G6 ✅ One `BatchAlert` object (list, PATCH, nullable `batchAlert` on detail).
- G7 ✅ `frame_id` on `VerdictFrame`; `frame_refs` hold frame ids; `SellerFrame.frameId`.
- G8 ✅ Mutations return the resource; DELETE/logout 204; retry-analysis `{status:"analyzing"}`.
- G9 ✅ `409 ALREADY_EXISTS` with `details.field`.
- G10 ✅ `activeChallengeId=null` in `reshoot_requested`/after expiry; next-step completed → 409, expired → 410; `lastChallengeStatus`.
- G11 ✅ The mock never computes scores.
- G12 ✅ Server-computed `buyerStatus`.
- G13 ✅ Alphabet `[A-HJ-NP-Z2-9]`; contract pattern is the source of truth.
- G14 ✅ `meta` validated → 400 `VALIDATION_FAILED`, attempt not counted.
- G15 ✅ URLs re-signed on every GET; web `staleTime` 5 min + refetch on focus + once on `<img>` error.

New gaps found during implementation are appended as G16+ (`TEMPORARY` defaults marked).

- **G16 (owner A) — `TEMPORARY`:** the verdict examples in `docs/04` §3.3 and `contracts/examples/valid/verdict.{docs,no-reference}.json` break the `docs/05` §4.3 formula (stated 86 vs computed 89; 74 vs 80, whose label would then be `accept`; `reference_match` 0.75 marked `ok` although < 0.8 is `weak`). Default: the mock uses its own four fixtures in `apps/web/src/mocks/fixtures/verdicts/`, checked against the formula by `verdict.test.ts`. Fix the examples before A4's golden tests rely on them.
- **G17 — `TEMPORARY`:** after a reload, W-14 has no step count (`BuyerRequest` has no `stepCount`; only `StartChallengeResponse` does). Default: the web shows `/4`, because `docs/05` §2.2 always makes 4 steps. Add `stepCount` to `BuyerRequest` if P1 focus challenges (3 steps) ship.

## 12. Risks & cuts

| Risk | Mitigation |
|---|---|
| iOS camera quirks discovered late (29/11) | B5 before B3/B4; staging mock deploy by the evening of 28/11; first device test right after B5.3 |
| The service worker is not active on the first load on some phones → mock requests hit Caddy → 502 | `await worker.start()` before render; check `navigator.serviceWorker.controller` and reload once if missing |
| Mock/real drift at switch-over | Endpoint groups switch together; dev validation (§10); real-smoke Playwright |
| C2 late → no real capture before A6 | B5 does not depend on it; the A6 session may need the real API, so escalate at the 21:00 sync on 29/11 |
| `localStorage` quota with frame blobs | Blobs are kept in memory only; the persisted state is small JSON |

**Cut first (per docs/07 §5, adapted):**
1. The W-21 batch alert card UI (keep the label on the request row).
2. The dev panel's per-endpoint toggles (keep the env var).
3. Playwright E-03 / E-12 (keep the manual checks).
4. W-24 delete-image.

**Never cut:** W-14 capture, W-23 + 3 actions, `/demo`, the mock deploy over HTTPS.
