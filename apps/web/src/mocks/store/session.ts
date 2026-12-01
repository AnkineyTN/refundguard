import type {
  BeatCompleteRequest,
  BeatCompleteResult,
  BeatUploadUrls,
  BeatView,
  BuyerSession,
  NextBeatRequest,
} from "@refundguard/contracts/types";
import { isVirtualCameraLabel } from "@/camera/metaCollector";
import { drawParams, FAIL_HINT_VI, renderInstruction } from "./catalog";
import { addLog, iso, LIMITS, MockError, photoItems, type Ctx, type MockAttempt, type MockBeat, type MockRequestItem, type MockSession, type MockState } from "./state";

const BUSY_HINT_VI = "Hệ thống đang bận";
const LATE_HINT_VI = "Đã quá thời gian cho nhịp này. Chụp lại nhanh hơn nhé.";

/** Resolves the session behind a tk_buyer cookie (request_id + device id). */
export function sessionFor(state: MockState, ctx: Ctx, requestId: string, dev: string): MockSession {
  const s = state.sessions[requestId];
  if (!s) throw new MockError(401, "unauthenticated", "Phiên chụp không còn. Mở lại link của shop.");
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

function expire(state: MockState, ctx: Ctx, s: MockSession): void {
  const req = state.requests[s.request_id];
  if (req && req.status === "capturing") {
    req.status = "capture_expired";
    addLog(req, ctx, "system", "capture_expired", `Phiên chụp hết hạn khi chưa xong ${s.beats.length} nhịp.`);
  }
}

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
  if (!isComplete(s)) return { next: "next_beat", attemptsLeft };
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
  const beat = current(s);
  const last = beat && lastAttempt(beat);
  const open = beat && last && last.outcome === null && ctx.now <= last.deadline_at + LIMITS.uploadGraceMs;
  return {
    status: isComplete(s) ? "complete" : "open",
    capture_expires_at: iso(s.expires_at),
    // Every photographed line in request order: nothing here says which one gets the rotate beat.
    items: photoItems(state.requests[requestId]!).map((i) => ({ item_label: i.item_label, quantity: i.quantity })),
    beats: s.beats.map((b) => ({ index: b.index, status: b.status })),
    current_beat: open ? view(state, s, beat, last, ctx) : null,
  };
}
