import type { CaptureMeta, FrameOutcome, HintCode } from "@refundguard/contracts/types";
import type { S } from "@/api/client";
import { contractErrors } from "@/lib/contracts";
import { generateChallenge, stepVariant } from "./generator";
import { HINT_VI, LATE_HINT_VI } from "./hints";
import { between, randomId, type Rng } from "./rng";
import { materializeVerdict } from "./verdict";
import {
  LIMITS,
  MockError,
  type ChallengeRec,
  type MockState,
  type RequestRec,
  type Scenario,
  type StepRec,
} from "./state";

export interface Ctx {
  now: number;
  rng: Rng;
  /** Origin used to build tracking URLs. */
  origin: string;
}

const REQUEST_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"; // = [A-HJ-NP-Z2-9]
const FINAL: ReadonlySet<S<"RequestStatus">> = new Set(["accepted", "rejected"]);
const REASONS = new Set(["damaged", "wrong_item", "missing_parts", "not_as_described"]);

const iso = (ms: number) => new Date(ms).toISOString();

function requestCode(rng: Rng): string {
  let c = "HS-";
  for (let i = 0; i < 6; i++) c += REQUEST_CODE_ALPHABET[Math.floor(rng.next() * REQUEST_CODE_ALPHABET.length)];
  return c;
}

function trackingUrl(ctx: Ctx, r: RequestRec): string {
  return `${ctx.origin}/r/${r.code}?t=${r.trackingToken}`;
}

export function buyerStatusOf(status: S<"RequestStatus">): S<"BuyerStatus"> {
  switch (status) {
    case "draft":
    case "capturing":
      return "in_progress";
    case "analyzing":
    case "analysis_failed":
    case "awaiting_review":
      return "under_review";
    default:
      return status;
  }
}

// ---------- lazy time-driven transitions ----------

/** Idle expiry (BR-09) and verdict materialization (BR-10). Pure function of `now`; no timers. */
export function tick(s: MockState, now: number, rng: Rng): void {
  for (const c of s.challenges) {
    if (c.status === "active" && now - c.lastActivityAt > LIMITS.idleTimeoutMs) {
      c.status = "expired";
      const r = s.requests.find((x) => x.id === c.requestId);
      if (r && r.activeChallengeId === c.id) r.activeChallengeId = null;
    }
  }
  for (const r of s.requests) {
    if (r.status === "analyzing" && r.verdictReadyAt !== null && now >= r.verdictReadyAt) {
      materializeVerdict(s, r, rng);
    }
  }
}

// ---------- access ----------

function ownRequest(s: MockState, code: string): RequestRec {
  const r = s.requests.find((x) => x.code === code);
  if (!r) throw new MockError(404, "NOT_FOUND", "Không tìm thấy hồ sơ.");
  if (!s.session.buyerRequestIds.includes(r.id)) {
    if (s.session.buyerRequestIds.length === 0) throw new MockError(401, "UNAUTHENTICATED", "Thiếu phiên người mua.");
    throw new MockError(403, "FORBIDDEN", "Không có quyền với hồ sơ này.");
  }
  return r;
}

function requestOfChallenge(s: MockState, c: ChallengeRec): RequestRec {
  const r = s.requests.find((x) => x.id === c.requestId)!;
  return ownRequest(s, r.code);
}

// ---------- requests ----------

export function createRequest(s: MockState, body: S<"CreateRequestBody">, ctx: Ctx): S<"CreateRequestResponse"> {
  const fields: Record<string, string> = {};
  const seller = s.sellers.find((x) => x.shopSlug === body.shopSlug);
  if (!seller) throw new MockError(404, "NOT_FOUND", "Không tìm thấy shop.");
  const orderCode = (body.orderCode ?? "").trim().toUpperCase();
  const email = (body.email ?? "").trim().toLowerCase();
  const product = s.products.find((p) => p.id === body.productId && p.sellerId === seller.id && p.isActive);
  if (orderCode.length < 3 || orderCode.length > 40) fields.orderCode = "length";
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) fields.email = "format";
  if (!product) fields.productId = "unknown";
  if (!REASONS.has(body.reason)) fields.reason = "enum";
  if ((body.description ?? "").length > 500) fields.description = "maxLength";
  if (Object.keys(fields).length) throw new MockError(400, "VALIDATION_FAILED", "Dữ liệu không hợp lệ.", { fields });

  // BR-02 (lean): per-email hourly limit only.
  const recent = s.rateLog.filter((e) => e.email === email && ctx.now - e.at < 3_600_000);
  if (recent.length >= LIMITS.emailRatePerHour) {
    const oldest = Math.min(...recent.map((e) => e.at));
    throw new MockError(429, "RATE_LIMITED", "Quá nhiều yêu cầu.", {
      retryAfterS: Math.ceil((oldest + 3_600_000 - ctx.now) / 1000),
    });
  }
  // BR-06: one open request per shop + order code + product.
  const open = s.requests.find(
    (r) => r.sellerId === seller.id && r.orderCode === orderCode && r.productId === product!.id && !FINAL.has(r.status),
  );
  if (open) throw new MockError(409, "REQUEST_ALREADY_OPEN", "Đơn này đã có hồ sơ đang mở.", { requestCode: open.code });

  let code = requestCode(ctx.rng);
  while (s.requests.some((r) => r.code === code)) code = requestCode(ctx.rng);
  const r: RequestRec = {
    id: randomId(ctx.rng, "req"),
    code,
    sellerId: seller.id,
    productId: product!.id,
    orderCode,
    email,
    reason: body.reason,
    description: body.description ?? "",
    status: "draft",
    trackingToken: randomId(ctx.rng, "tok"),
    challengeCount: 0,
    activeChallengeId: null,
    sellerMessage: null,
    decision: null,
    createdAt: ctx.now,
    verdictReadyAt: null,
    scenarioAtSubmit: null,
    verdictId: null,
  };
  s.requests.push(r);
  s.rateLog.push({ email, at: ctx.now });
  s.session.buyerRequestIds.push(r.id);
  return { requestCode: r.code, status: r.status, trackingUrl: trackingUrl(ctx, r) };
}

export function exchangeToken(s: MockState, body: S<"TrackExchangeBody">): S<"TrackExchangeResponse"> {
  const r = s.requests.find((x) => x.code === body.requestCode);
  if (!r) throw new MockError(404, "NOT_FOUND", "Không tìm thấy hồ sơ.");
  if (r.trackingToken !== body.token) throw new MockError(403, "FORBIDDEN", "Link theo dõi không hợp lệ hoặc đã được đổi.");
  if (!s.session.buyerRequestIds.includes(r.id)) s.session.buyerRequestIds.push(r.id);
  return { requestCode: r.code };
}

export function rotateTrackingLink(s: MockState, code: string, ctx: Ctx): S<"TrackingLinkResponse"> {
  const r = ownRequest(s, code);
  r.trackingToken = randomId(ctx.rng, "tok");
  return { trackingUrl: trackingUrl(ctx, r) };
}

export function buyerView(s: MockState, code: string, ctx: Ctx): S<"BuyerRequest"> {
  tick(s, ctx.now, ctx.rng);
  const r = ownRequest(s, code);
  const product = s.products.find((p) => p.id === r.productId)!;
  const last = s.challenges.filter((c) => c.requestId === r.id).sort((a, b) => b.attemptNo - a.attemptNo)[0];
  return {
    requestCode: r.code,
    status: r.status,
    buyerStatus: buyerStatusOf(r.status),
    product: { sku: product.sku, name: product.name },
    reason: r.reason,
    challengesUsed: r.challengeCount,
    challengesMax: LIMITS.maxChallenges,
    activeChallengeId: r.activeChallengeId,
    lastChallengeStatus: last?.status ?? null,
    sellerMessage: r.sellerMessage,
    decision: r.decision,
  };
}

// ---------- challenges & steps ----------

export function startChallenge(s: MockState, code: string, ctx: Ctx): S<"StartChallengeResponse"> {
  tick(s, ctx.now, ctx.rng);
  const r = ownRequest(s, code);
  if (r.activeChallengeId) throw new MockError(409, "INVALID_STATE", "Đang có phiên chụp.");
  if (!["draft", "capturing", "reshoot_requested"].includes(r.status)) {
    throw new MockError(409, "INVALID_STATE", "Hồ sơ không ở trạng thái chụp.");
  }
  if (r.challengeCount >= LIMITS.maxChallenges) throw new MockError(409, "NO_ATTEMPTS_LEFT", "Đã hết lượt chụp.");
  const seed = randomId(ctx.rng, "seed");
  const gen = generateChallenge(r.reason, ctx.rng, seed);
  const c: ChallengeRec = {
    id: randomId(ctx.rng, "chl"),
    requestId: r.id,
    attemptNo: r.challengeCount + 1,
    status: "active",
    seed,
    lastActivityAt: ctx.now,
    checks: 0,
  };
  s.challenges.push(c);
  for (const st of gen.steps) {
    s.steps.push({
      id: randomId(ctx.rng, "stp"),
      challengeId: c.id,
      index: st.index,
      kind: st.kind,
      params: st.params,
      instructionVi: st.instruction_vi,
      timeLimitS: st.time_limit_s,
      status: "pending",
      attempts: 0,
      issuedAt: null,
      deadlineAt: null,
      awaitingRetry: false,
      keepParams: false,
    });
  }
  r.challengeCount += 1;
  r.activeChallengeId = c.id;
  r.status = "capturing";
  r.sellerMessage = null;
  r.decision = null;
  return {
    challengeId: c.id,
    attemptNo: c.attemptNo,
    stepCount: gen.steps.length,
    steps: stepsOf(s, c.id).map((x) => ({ index: x.index, kind: x.kind, status: x.status })),
  };
}

function stepsOf(s: MockState, challengeId: string): StepRec[] {
  return s.steps.filter((x) => x.challengeId === challengeId).sort((a, b) => a.index - b.index);
}

function issue(step: StepRec, now: number, rng: Rng): void {
  if (step.attempts > 0 && !step.keepParams) {
    const v = stepVariant(step, rng);
    step.params = v.params;
    step.instructionVi = v.instruction_vi;
  }
  step.attempts += 1;
  step.status = "issued";
  step.issuedAt = now;
  step.deadlineAt = now + step.timeLimitS * 1000;
  step.awaitingRetry = false;
  step.keepParams = false;
}

function nextStepView(step: StepRec, now: number): S<"NextStepResponse"> {
  return {
    stepId: step.id,
    index: step.index,
    kind: step.kind,
    attemptNo: step.attempts,
    instructionVi: step.instructionVi,
    params: step.params,
    timeLimitS: step.timeLimitS,
    issuedAt: iso(step.issuedAt!),
    deadlineAt: iso(step.deadlineAt!),
    serverNow: iso(now),
  };
}

function completeChallenge(s: MockState, c: ChallengeRec, r: RequestRec, ctx: Ctx): void {
  c.status = "completed";
  r.activeChallengeId = null;
  r.status = "analyzing";
  r.scenarioAtSubmit = s.settings.scenario;
  r.verdictReadyAt = ctx.now + between(ctx.rng, s.settings.verdictLatencyMs);
}

/** After a non-pass outcome on `step`: retry, fail-and-advance, or complete the challenge. */
function afterNonPass(s: MockState, step: StepRec, keepParams: boolean): void {
  if (keepParams || step.attempts < LIMITS.maxStepAttempts) {
    step.awaitingRetry = true;
    step.keepParams = keepParams;
  } else {
    step.status = "failed";
  }
}

function recordLateFrame(s: MockState, step: StepRec, receivedAt: number, rng: Rng, meta: CaptureMeta | null = null) {
  s.frames.push({
    id: randomId(rng, "frm"),
    stepId: step.id,
    attemptNo: step.attempts,
    params: step.params,
    outcome: "late",
    hintCode: null,
    issuedAt: step.issuedAt!,
    receivedAt,
    captureMeta: meta,
    hasImage: false,
  });
  afterNonPass(s, step, false);
}

export function nextStep(s: MockState, challengeId: string, ctx: Ctx): S<"NextStepResponse"> {
  tick(s, ctx.now, ctx.rng);
  const c = s.challenges.find((x) => x.id === challengeId);
  if (!c) throw new MockError(404, "NOT_FOUND", "Không tìm thấy phiên chụp.");
  const r = requestOfChallenge(s, c);
  if (c.status === "completed") throw new MockError(409, "INVALID_STATE", "Phiên chụp đã hoàn tất.");
  if (c.status === "expired") throw new MockError(410, "CHALLENGE_EXPIRED", "Phiên chụp đã hết hạn.");
  c.lastActivityAt = ctx.now;
  const steps = stepsOf(s, c.id);
  const current = steps.find((x) => x.status === "issued");
  if (current) {
    const overdue = ctx.now > current.deadlineAt! + LIMITS.uploadGraceMs;
    if (!current.awaitingRetry && !overdue) return nextStepView(current, ctx.now); // idempotent
    if (!current.awaitingRetry && overdue) recordLateFrame(s, current, ctx.now, ctx.rng); // tab closed mid-step
    if (current.status === "issued") {
      issue(current, ctx.now, ctx.rng);
      return nextStepView(current, ctx.now);
    }
  }
  const pending = steps.find((x) => x.status === "pending");
  if (!pending) {
    completeChallenge(s, c, r, ctx);
    throw new MockError(409, "INVALID_STATE", "Phiên chụp đã hoàn tất.");
  }
  issue(pending, ctx.now, ctx.rng);
  return nextStepView(pending, ctx.now);
}

// ---------- frames ----------

export interface FrameInput {
  imageType: string;
  imageSize: number;
  metaRaw: string | null;
}

export interface FrameAccepted {
  result: S<"FrameResult">;
  /** Set when an image should be stored (IndexedDB) under this frame id. */
  frameId: string | null;
}

function decideOutcome(scenario: Scenario, step: StepRec, c: ChallengeRec): { outcome: FrameOutcome; hint: HintCode | null } {
  if (scenario === "service_busy_once" && c.checks === 1) return { outcome: "unclear", hint: "service_busy" };
  if (scenario === "wrong_code_twice" && step.index === 0) return { outcome: "fail", hint: "code_mismatch" };
  return { outcome: "pass", hint: null };
}

export function submitFrame(s: MockState, stepId: string, input: FrameInput, ctx: Ctx): FrameAccepted {
  tick(s, ctx.now, ctx.rng);
  const step = s.steps.find((x) => x.id === stepId);
  if (!step) throw new MockError(404, "NOT_FOUND", "Không tìm thấy nhịp.");
  const c = s.challenges.find((x) => x.id === step.challengeId)!;
  const r = requestOfChallenge(s, c);
  if (c.status === "expired") throw new MockError(410, "CHALLENGE_EXPIRED", "Phiên chụp đã hết hạn.");
  if (c.status !== "active" || step.status !== "issued" || step.awaitingRetry) {
    throw new MockError(409, "INVALID_STATE", "Nhịp này không chờ ảnh.");
  }
  if (input.imageType !== "image/jpeg") throw new MockError(415, "UNSUPPORTED_MEDIA", "Chỉ nhận ảnh JPEG.");
  if (input.imageSize > LIMITS.maxUploadBytes) throw new MockError(413, "PAYLOAD_TOO_LARGE", "Ảnh vượt 2 MB.");
  // G14: validate meta before anything is stored or counted.
  let meta: unknown;
  try {
    meta = input.metaRaw === null ? undefined : JSON.parse(input.metaRaw);
  } catch {
    meta = undefined;
  }
  const metaErrors = meta === undefined ? ["/ meta missing or not JSON"] : contractErrors("capture_meta", meta);
  if (metaErrors.length) throw new MockError(400, "VALIDATION_FAILED", "meta không hợp lệ.", { fields: { meta: metaErrors } });
  const captureMeta = meta as CaptureMeta;
  s.lastCaptureMeta = captureMeta;
  c.lastActivityAt = ctx.now;

  const scenario = s.settings.scenario;
  const forcedLate = scenario === "late_frame" && step.index === 1 && step.attempts === 1;
  if (forcedLate || ctx.now > step.deadlineAt! + LIMITS.uploadGraceMs) {
    const attemptNo = step.attempts;
    recordLateFrame(s, step, ctx.now, ctx.rng, captureMeta);
    const result = frameResult(s, c, r, step, attemptNo, "late", LATE_HINT_VI, ctx);
    throw new MockError(422, "STEP_DEADLINE_EXCEEDED", "Đã quá thời gian cho nhịp này.", result);
  }

  c.checks += 1;
  const { outcome, hint } = decideOutcome(scenario, step, c);
  const attemptNo = step.attempts;
  const frameId = randomId(ctx.rng, "frm");
  s.frames.push({
    id: frameId,
    stepId: step.id,
    attemptNo,
    params: step.params,
    outcome,
    hintCode: hint,
    issuedAt: step.issuedAt!,
    receivedAt: ctx.now,
    captureMeta,
    hasImage: true,
  });
  if (outcome === "pass") step.status = "passed";
  else if (hint === "service_busy") {
    step.attempts -= 1; // docs/03: AI failure does not consume the attempt
    afterNonPass(s, step, true);
  } else afterNonPass(s, step, false);
  return { result: frameResult(s, c, r, step, attemptNo, outcome, hint ? HINT_VI[hint] : null, ctx), frameId };
}

function frameResult(
  s: MockState,
  c: ChallengeRec,
  r: RequestRec,
  step: StepRec,
  attemptNo: number,
  outcome: FrameOutcome,
  hintVi: string | null,
  ctx: Ctx,
): S<"FrameResult"> {
  let next: S<"FrameResult">["next"];
  if (step.status === "issued") next = "retry";
  else if (stepsOf(s, c.id).some((x) => x.status === "pending")) next = "next_step";
  else {
    completeChallenge(s, c, r, ctx);
    next = "challenge_completed";
  }
  return { attemptNo, outcome, hintVi, stepStatus: step.status, next, challengeStatus: c.status };
}
