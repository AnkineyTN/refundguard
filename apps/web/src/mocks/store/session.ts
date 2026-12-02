import type {
  BeatCompleteRequest,
  BeatCompleteResult,
  BeatUploadUrls,
  BeatView,
  BuyerSession,
  NextBeatRequest,
  SignalKey,
} from "@refundguard/contracts/types";
import { isVirtualCameraLabel } from "@/camera/metaCollector";
import { drawParams, extraTemplateFor, FAIL_HINT_VI, renderInstruction } from "./catalog";
import {
  addLog,
  iso,
  LIMITS,
  MockError,
  photoItems,
  type Ctx,
  type MockAttempt,
  type MockBeat,
  type MockRequest,
  type MockRequestItem,
  type MockSession,
  type MockState,
} from "./state";

const BUSY_HINT_VI = "Hệ thống đang bận";
const LATE_HINT_VI = "Đã quá thời gian cho nhịp này. Chụp lại nhanh hơn nhé.";

/** Resolves the session behind a tk_buyer cookie (request_id + device id). */
export function sessionFor(state: MockState, ctx: Ctx, requestId: string, dev: string): MockSession {
  const s = state.sessions[requestId];
  if (!s) throw new MockError(401, "unauthenticated", "Phiên chụp không còn. Mở lại link của shop.");
  if (state.requests[requestId]?.status === "reopened") throw new MockError(410, "session_expired", "Phiên chụp đã hết hạn."); // the seller took the request back (api.md, load_session)
  if (s.dev !== dev) throw new MockError(409, "session_moved", "Phiên chụp đã chuyển sang điện thoại khác.");
  if (ctx.now > s.expires_at && !isComplete(s)) {
    expire(state, ctx, s);
    throw new MockError(410, "session_expired", "Phiên chụp đã hết hạn.");
  }
  return s;
}

function isComplete(s: MockSession): boolean {
  return s.beats.every((b) => b.status === "passed" || b.status === "failed");
}

/**
 * A `capturing` request whose 30 minutes ran out ends as `capture_expired` and frees the order lines that still point
 * at it, like the API does on every read (api.md, F3). `settle` calls it before every mock operation.
 */
export function expireCapture(state: MockState, ctx: Ctx, s: MockSession): void {
  const req = state.requests[s.request_id];
  if (!req || req.status !== "capturing") return;
  req.status = "capture_expired";
  const order = state.orders.find((o) => o.shop_id === req.shop_id && o.order_code === req.order_code);
  for (const i of req.items) if (order && order.active_requests[i.item_id] === req.request_id) delete order.active_requests[i.item_id];
  addLog(req, ctx, "system", "capture_expired", `Phiên chụp hết hạn khi chưa xong ${s.beats.length} nhịp.`);
}

const expire = expireCapture;

const current = (s: MockSession): MockBeat | undefined => s.beats.find((b) => b.status === "pending" || b.status === "issued");
const lastAttempt = (b: MockBeat): MockAttempt | undefined => b.attempts[b.attempts.length - 1];

/** The request items a beat shows, in beat order. */
function unitsOf(state: MockState, s: MockSession, beat: MockBeat): MockRequestItem[] {
  const req = state.requests[s.request_id]!;
  return beat.item_ids.map((id) => req.items.find((i) => i.item_id === id)!);
}

function view(state: MockState, s: MockSession, beat: MockBeat, a: MockAttempt, ctx: Ctx): BeatView {
  const units = unitsOf(state, s, beat);
  return {
    index: beat.index,
    role: beat.role,
    attempt: a.attempt,
    max_attempts: LIMITS.maxAttempts,
    template_id: beat.template_id,
    product_names: units.map((u) => u.product_name),
    item_labels: units.map((u) => u.item_label),
    item_quantities: units.map((u) => u.quantity),
    instruction_vi: a.instruction_vi,
    time_limit_s: LIMITS.beatTimeLimitS,
    issued_at: iso(a.issued_at),
    deadline_at: iso(a.deadline_at),
    server_now: iso(ctx.now),
  };
}

function issue(state: MockState, s: MockSession, beat: MockBeat, ctx: Ctx, attemptNo: number, avoid?: MockAttempt): MockAttempt {
  const params = avoid && beat.retry === "same" ? avoid.params : drawParams(beat.template_id, ctx.rng, avoid?.params);
  const units = unitsOf(state, s, beat);
  const location = beat.role === "overview" ? null : (units[0]?.damage_location_vi ?? null);
  const a: MockAttempt = {
    attempt: attemptNo,
    params,
    instruction_vi: renderInstruction(beat.template_id, params, units.map((u) => u.item_label), location),
    issued_at: ctx.now,
    deadline_at: ctx.now + LIMITS.beatTimeLimitS * 1000,
    outcome: null,
    hint_vi: null,
    frame_keys: [],
    capture_meta: null,
    completed_at: null,
  };
  beat.status = "issued";
  return a;
}

type Next = BeatCompleteResult["next"];

/** Closes the open attempt with an outcome and decides what comes next (docs/contracts/api.md §6). */
function close(state: MockState, ctx: Ctx, s: MockSession, beat: MockBeat, a: MockAttempt, outcome: MockAttempt["outcome"] & string, hint: string | null, counted: boolean): { next: Next; attemptsLeft: number } {
  a.outcome = outcome;
  a.hint_vi = hint;
  a.completed_at = ctx.now;
  if (!counted) {
    beat.retry = "same";
    return { next: "retry", attemptsLeft: LIMITS.maxAttempts - a.attempt + 1 };
  }
  const attemptsLeft = LIMITS.maxAttempts - a.attempt;
  if (outcome !== "pass" && attemptsLeft > 0) {
    beat.retry = "new";
    return { next: "retry", attemptsLeft };
  }
  beat.status = outcome === "pass" ? "passed" : "failed";
  beat.retry = null;
  const req = state.requests[s.request_id]!;
  addLog(req, ctx, "system", "beat_completed", `Nhịp ${beat.index}: ${beat.status === "passed" ? "đạt" : "không đạt"}.`);
  if (beat.role === "extra") {
    for (const item of req.items) if (item.extra?.beat_index === beat.index) item.extra.status = "done";
  }
  if (!isComplete(s)) return { next: "next_beat", attemptsLeft };
  if (beat.role === "extra") {
    // Exit (a) of data.md "Nhịp bổ sung (P1)": every extra beat is done, so the session completes and the photographed lines are reassessed.
    req.status = "assessing";
    req.reassess = true;
    req.extra_deadline_at = null;
    req.assess_ready_at = ctx.now + LIMITS.verdictLatencyMs[state.settings.latency];
    addLog(req, ctx, "system", "capture_completed", "Người mua chụp xong nhịp bổ sung.");
    return { next: "done", attemptsLeft };
  }
  req.status = "assessing";
  req.assess_ready_at = ctx.now + LIMITS.verdictLatencyMs[state.settings.latency];
  addLog(req, ctx, "system", "capture_completed", `Người mua chụp xong ${s.beats.length} nhịp.`);
  return { next: "done", attemptsLeft };
}

/** Endpoint 24. Idempotent while a beat is open; an abandoned beat past its deadline becomes late first. */
export function nextBeat(state: MockState, ctx: Ctx, requestId: string, dev: string, body: NextBeatRequest): BeatView {
  if (body.camera_ready !== true) {
    throw new MockError(400, "validation_failed", "Cần bật camera trước khi nhận nhịp.", {
      fields: [{ field: "camera_ready", message_vi: "Bật camera trước." }],
    });
  }
  const s = sessionFor(state, ctx, requestId, dev);
  for (;;) {
    const beat = current(s);
    if (!beat) throw new MockError(409, "session_complete", "Bạn đã chụp xong.");
    const last = lastAttempt(beat);
    if (beat.status === "pending" || !last) {
      if (beat.index === 1 && beat.attempts.length === 0) addLog(state.requests[requestId]!, ctx, "buyer", "capture_started", "Camera đã bật; bắt đầu nhịp 1.");
      const a = issue(state, s, beat, ctx, 1);
      beat.attempts.push(a);
      return view(state, s, beat, a, ctx);
    }
    if (last.outcome === null) {
      if (ctx.now <= last.deadline_at + LIMITS.uploadGraceMs) return view(state, s, beat, last, ctx);
      close(state, ctx, s, beat, last, "late", LATE_HINT_VI, true);
      continue;
    }
    if (beat.retry === "same") {
      // Same attempt number means same frame keys: drop the busy try's uploads so the retry must PUT again.
      for (const k of last.frame_keys) delete state.uploads[k];
      const shopId = state.requests[requestId]!.shop_id;
      for (let f = 0; f < LIMITS.framesPerBeat; f++) delete state.uploads[frameKey(shopId, requestId, beat.index, last.attempt, f)];
      const a = issue(state, s, beat, ctx, last.attempt, last);
      beat.retry = null;
      beat.attempts[beat.attempts.length - 1] = a;
      return view(state, s, beat, a, ctx);
    }
    if (beat.retry === "new") {
      const a = issue(state, s, beat, ctx, last.attempt + 1, last);
      beat.retry = null;
      beat.attempts.push(a);
      return view(state, s, beat, a, ctx);
    }
    throw new Error("unreachable beat state");
  }
}

function openAttempt(s: MockSession, index: number): { beat: MockBeat; a: MockAttempt } {
  const beat = current(s);
  // No beat left and the index is an extra beat (closed, or gone because the seller decided or the 10 minutes ran out): the extra phase is over.
  if (!beat && !s.beats.some((b) => b.index === index && b.role !== "extra")) throw new MockError(409, "session_complete", "Bạn đã chụp xong.");
  if (!beat || index < beat.index) throw new MockError(410, "beat_closed", "Nhịp này đã đóng.");
  const a = lastAttempt(beat);
  if (index > beat.index || !a) throw new MockError(409, "beat_not_ready", "Nhịp này chưa tới lượt.");
  if (a.outcome !== null) throw new MockError(410, "beat_closed", "Lần chụp này đã đóng.");
  return { beat, a };
}

export const frameKey = (shopId: string, requestId: string, index: number, attempt: number, frame: number) =>
  `frames/${shopId}/${requestId}/b${index}-a${attempt}-f${frame}.jpg`;

/** Endpoint 25: 3 PUT URLs for the open attempt, valid until deadline + 5 s. */
export function uploadUrls(state: MockState, ctx: Ctx, requestId: string, dev: string, index: number): BeatUploadUrls {
  const s = sessionFor(state, ctx, requestId, dev);
  const { a } = openAttempt(s, index);
  const shopId = state.requests[requestId]!.shop_id;
  const exp = a.deadline_at + LIMITS.uploadGraceMs;
  return {
    index,
    attempt: a.attempt,
    content_type: "image/jpeg",
    expires_at: iso(exp),
    frames: [0, 1, 2].map((f) => ({
      frame_index: f,
      upload_url: `${ctx.origin}/__mock-s3/${encodeURIComponent(frameKey(shopId, requestId, index, a.attempt, f))}?exp=${exp}`,
    })),
  };
}

/** Parses a mock upload URL into its object key and expiry. */
export function parseUploadUrl(url: string): { key: string; exp: number } | null {
  const m = /\/__mock-s3\/([^?]+)\?exp=(\d+)/.exec(url);
  return m ? { key: decodeURIComponent(m[1]!), exp: Number(m[2]) } : null;
}

/** The PUT side of a presigned URL; returns false when the URL has expired. */
export function recordUpload(state: MockState, ctx: Ctx, url: string, size: number): boolean {
  const parsed = parseUploadUrl(url);
  if (!parsed || ctx.now > parsed.exp) return false;
  state.uploads[parsed.key] = size;
  return true;
}

function decide(state: MockState, s: MockSession, beat: MockBeat, a: MockAttempt): { outcome: "pass" | "fail" | "unclear"; busy: boolean } {
  const scenario = state.requests[s.request_id]!.scenario;
  if (scenario === "service_busy_once" && beat.index === 1 && !beat.busy_used) {
    beat.busy_used = true;
    return { outcome: "unclear", busy: true };
  }
  if (scenario === "wrong_gesture_twice" && beat.index === 1) return { outcome: "fail", busy: false };
  void a;
  return { outcome: "pass", busy: false };
}

/** Endpoint 26. */
export function completeBeat(state: MockState, ctx: Ctx, requestId: string, dev: string, index: number, body: BeatCompleteRequest): BeatCompleteResult {
  const s = sessionFor(state, ctx, requestId, dev);
  const { beat, a } = openAttempt(s, index);
  if (body.attempt !== a.attempt) throw new MockError(409, "invalid_state", "Lần chụp không khớp. Tải lại trang.");
  const shopId = state.requests[requestId]!.shop_id;
  const keys = [0, 1, 2].map((f) => frameKey(shopId, requestId, index, a.attempt, f));
  if (keys.some((k) => !(k in state.uploads))) throw new MockError(422, "frames_missing", "Chưa tải đủ 3 khung hình. Chụp lại nhịp này.");
  if (keys.some((k) => state.uploads[k]! > LIMITS.frameMaxBytes)) throw new MockError(413, "frame_too_large", "Ảnh quá lớn.");
  a.frame_keys = keys;
  a.capture_meta = body.capture_meta;
  // Mock stand-in for the capture_integrity check: a virtual camera driver label forces that verdict.
  if (isVirtualCameraLabel(body.capture_meta.camera_label)) state.requests[requestId]!.scenario = "virtual_camera";
  const scenario = state.requests[requestId]!.scenario;
  const forcedLate = scenario === "late_frame" && index === 2 && a.attempt === 1;
  let res: { next: Next; attemptsLeft: number };
  let outcome: BeatCompleteResult["outcome"];
  if (forcedLate || ctx.now > a.deadline_at + LIMITS.uploadGraceMs) {
    outcome = "late";
    res = close(state, ctx, s, beat, a, "late", LATE_HINT_VI, true);
  } else {
    const d = decide(state, s, beat, a);
    outcome = d.outcome;
    const hint = d.busy ? BUSY_HINT_VI : d.outcome === "pass" ? null : (FAIL_HINT_VI[beat.template_id] ?? null);
    res = close(state, ctx, s, beat, a, d.outcome, hint, !d.busy);
  }
  return { index, attempt: a.attempt, outcome, hint_vi: a.hint_vi, next: res.next, attempts_left: res.attemptsLeft };
}

/** Endpoint 21. */
export function getSession(state: MockState, ctx: Ctx, requestId: string, dev: string): BuyerSession {
  const s = sessionFor(state, ctx, requestId, dev);
  const req = state.requests[requestId]!;
  const beat = current(s);
  const last = beat && lastAttempt(beat);
  const open = beat && last && last.outcome === null && ctx.now <= last.deadline_at + LIMITS.uploadGraceMs;
  // Only the extra_beat scenario behaves like the server with EXTRA_BEAT_ENABLED on; every other one stays as with the flag off.
  const p1 = req.scenario === "extra_beat";
  const extraPending = req.status === "awaiting_extra" && s.beats.some((b) => b.role === "extra" && (b.status === "pending" || b.status === "issued"));
  const status: BuyerSession["status"] = extraPending ? "extra_pending" : !isComplete(s) ? "open" : p1 && req.status === "assessing" && !req.reassess ? "assessing" : "complete";
  const p1Fields: Partial<BuyerSession> = p1
    ? {
        extra_expires_at: extraPending && req.extra_deadline_at != null ? iso(req.extra_deadline_at) : null,
        extra_items: extraPending ? req.items.filter((i) => i.extra?.status === "pending").map((i) => ({ item_label: i.item_label, quantity: i.quantity })) : [],
        server_now: iso(ctx.now),
      }
    : {};
  return {
    ...p1Fields,
    status,
    capture_expires_at: iso(s.expires_at),
    // Every photographed line in request order: nothing here says which one gets the rotate beat.
    items: photoItems(state.requests[requestId]!).map((i) => ({ item_label: i.item_label, quantity: i.quantity })),
    beats: s.beats.map((b) => ({ index: b.index, status: b.status })),
    current_beat: open ? view(state, s, beat, last, ctx) : null,
  };
}

/**
 * (P1) After the first verdicts: one extra beat for each line labelled need_more_evidence, numbered after the last beat
 * (docs/contracts/api.md "Nhịp bổ sung trong pipeline"). Returns false when no line gets one.
 */
export function issueExtraBeats(state: MockState, ctx: Ctx, req: MockRequest, s: MockSession): boolean {
  if (s.expires_at - ctx.now < LIMITS.extraMinSessionLeftMs) return false;
  const target: SignalKey = "damage_consistency";
  const templateId = extraTemplateFor(target);
  if (!templateId) return false;
  let index = s.beats.length + 1;
  for (const item of photoItems(req)) {
    if (item.label !== "need_more_evidence") continue;
    s.beats.push({ index, role: "extra", template_id: templateId, item_ids: [item.item_id], status: "pending", attempts: [], retry: null, busy_used: false });
    item.extra = { status: "pending", target_signal: target, beat_index: index };
    addLog(req, ctx, "system", "extra_beat_requested", `${item.item_label}: mời người mua chụp thêm 1 nhịp.`);
    index++;
  }
  if (!req.items.some((i) => i.extra?.status === "pending")) return false;
  req.extra_deadline_at = Math.min(ctx.now + LIMITS.extraWindowMs, s.expires_at);
  req.status = "awaiting_extra";
  return true;
}

/**
 * (P1) Ends the extra phase without the buyer finishing it: exit (b) when the 10 minutes run out, exit (c) when the
 * seller decides or reopens first (docs/contracts/data.md "Nhịp bổ sung (P1)"). Pending lines become expired or
 * cancelled and the session completes; expired with a photographed line goes back to assessing for the reassessment.
 */
export function endExtraPhase(state: MockState, ctx: Ctx, req: MockRequest, how: "expired" | "cancelled"): void {
  const s = state.sessions[req.request_id];
  const ended = new Set<number>();
  for (const item of req.items) {
    if (item.extra?.status !== "pending") continue;
    item.extra.status = how;
    ended.add(item.extra.beat_index);
    if (how === "expired") addLog(req, ctx, "system", "extra_beat_expired", `${item.item_label}: hết hạn, người mua không chụp thêm.`);
    else addLog(req, ctx, "seller", "extra_beat_cancelled", `${item.item_label}: hủy nhịp chụp thêm vì người bán đã quyết định.`);
  }
  if (s) {
    // Beats never issued disappear; one in progress is closed, so its next upload or completion gets session_complete.
    s.beats = s.beats.filter((b) => !(ended.has(b.index) && b.attempts.length === 0));
    for (const b of s.beats) if (ended.has(b.index)) b.status = "failed";
  }
  req.extra_deadline_at = null;
  if (how === "expired" && req.items.some((i) => i.extra?.status === "done")) {
    req.status = "assessing";
    req.reassess = true;
    req.assess_ready_at = ctx.now + LIMITS.verdictLatencyMs[state.settings.latency];
  } else {
    req.status = "ready";
  }
}
