import type {
  ApiErrorCode,
  ApiErrorDetails,
  BeatAttemptOutcome,
  BeatParams,
  BeatStatus,
  CaptureMeta,
  ComplaintGroup,
  DecisionEmailView,
  DecisionView,
  ExtraBeatView,
  LogEntry,
  ItemId,
  RequestLabel,
  RequestStatus,
  Verdict,
  WrongItemKind,
} from "@refundguard/contracts/types";
import type { AssistantOutcome } from "./assistant";
import type { EmailOutcome } from "./decisionEmail";
import type { Rng } from "./rng";

/** Forced outcomes for demos and tests (dev panel, ?scenario=). */
export const SCENARIOS = [
  "all_pass",
  "wrong_gesture_twice",
  "late_frame",
  "service_busy_once",
  "not_verifiable",
  "wrong_item",
  "virtual_camera",
  "assess_failed",
  "extra_beat",
] as const;
export type Scenario = (typeof SCENARIOS)[number];

export const SCENARIO_VI: Record<Scenario, string> = {
  all_pass: "Mọi nhịp đạt → Đáng tin",
  wrong_gesture_twice: "Nhịp 1 sai cử chỉ 2 lần → không thể Đáng tin",
  late_frame: "Nhịp 2 lần đầu quá giờ",
  service_busy_once: "Hệ thống bận 1 lần (không tính lượt)",
  not_verifiable: "Khiếu nại thiếu hàng → Chưa xác thực bằng ảnh",
  wrong_item: "Sai mẫu, sai màu",
  virtual_camera: "Camera ảo → Nghi giả",
  assess_failed: "Thẩm định lỗi → Chờ người xem",
  extra_beat: "Cần thêm bằng chứng, mời chụp thêm",
};

/** Per-call context: the mock server clock, randomness and the origin used for absolute URLs. */
export interface Ctx {
  now: number;
  rng: Rng;
  origin: string;
}

/** Thrown by store functions; handlers turn it into the api_error_response envelope. */
export class MockError extends Error {
  constructor(
    readonly status: number,
    readonly code: ApiErrorCode,
    readonly messageVi: string,
    readonly details: ApiErrorDetails = {},
  ) {
    super(`${status} ${code}`);
  }
}

export interface MockShop {
  shop_id: string;
  shop_name: string;
  full_name: string;
  phone: string;
  email: string;
  password: string;
  is_demo: boolean;
  failed_logins: number[];
}

export interface MockProduct {
  product_id: string;
  shop_id: string;
  name: string;
  price_vnd: number;
  /** Paths under the web origin (mock assets) or blob keys of uploaded images. */
  images: { image_id: string; path: string }[];
  created_at: string;
  is_sample: boolean;
}

export interface MockOrder {
  shop_id: string;
  order_code: string;
  /** Order lines i1..i10, each a different product with a quantity (docs/contracts/api.md §5 "Tạo đơn"). */
  items: MockOrderItem[];
  order_value_vnd: number;
  created_at: string;
  is_trial: boolean;
  /** True from the first request on and never reset, even when every request is reopened; it locks edit and delete. */
  has_requests: boolean;
  /** item_id → active request_id (docs/contracts/data.md, table `orders`). */
  active_requests: Record<ItemId, string>;
}

export interface MockOrderItem {
  item_id: ItemId;
  product_id: string;
  product_name: string;
  /** Price of one unit. */
  price_vnd: number;
  /** 1–99. */
  quantity: number;
  /** price_vnd × quantity. */
  line_value_vnd: number;
}

export interface MockAttempt {
  attempt: number;
  params: BeatParams;
  instruction_vi: string;
  issued_at: number;
  deadline_at: number;
  outcome: BeatAttemptOutcome | null;
  hint_vi: string | null;
  frame_keys: string[];
  capture_meta: CaptureMeta | null;
  completed_at: number | null;
}

export interface MockBeat {
  index: number;
  role: "overview" | "closeup" | "rotate" | "extra";
  template_id: string;
  /** Units this beat shows: up to 4 for an overview, one otherwise. */
  item_ids: ItemId[];
  status: BeatStatus;
  attempts: MockAttempt[];
  /** What the next beats/next must do after a closed attempt. */
  retry: "new" | "same" | null;
  busy_used: boolean;
}

export interface MockSession {
  request_id: string;
  dev: string;
  expires_at: number;
  beats: MockBeat[];
}

/** One order line of a request, with its own group, verdict, label and decision. */
export interface MockRequestItem extends MockOrderItem {
  /** Equal to product_name since T03 (the " (món k/m)" suffix is gone). */
  item_label: string;
  complaint_text: string;
  group: ComplaintGroup;
  wrong_item_kind: WrongItemKind | null;
  damage_location_vi: string | null;
  product_mismatch: boolean;
  label: RequestLabel | null;
  trust_score: number | null;
  verdict: Verdict | null;
  decision: DecisionView | null;
  /** (P1) The extra beat of this line, if one was issued (requests.items[].extra of docs/contracts/data.md). */
  extra?: ExtraBeatView | null;
}

export interface MockRequest {
  request_id: string;
  shop_id: string;
  order_code: string;
  buyer: { full_name: string; email: string };
  created_at: string;
  items: MockRequestItem[];
  status: RequestStatus;
  frames_deleted: boolean;
  is_sample: boolean;
  scenario: Scenario;
  assess_ready_at: number | null;
  /** (P1) End of the invitation to photograph more; set while awaiting_extra. */
  extra_deadline_at?: number | null;
  /** (P1) The pending assessment is the reassessment after the extra beats (never issues extra beats again). */
  reassess?: boolean;
  /** (E1) Calls of endpoint 15 so far; the round of the next decision email is this plus 1. */
  decision_rounds?: number;
  /** (E1) Decision emails of the request, newest last (RequestDetail.emails). */
  emails?: DecisionEmailView[];
  log: LogEntry[];
}

export interface MockState {
  version: 4;
  shops: MockShop[];
  products: MockProduct[];
  orders: MockOrder[];
  requests: Record<string, MockRequest>;
  sessions: Record<string, MockSession>;
  handoffs: Record<string, { request_id: string; expires_at: number; used: boolean }>;
  /** Uploaded object keys → byte size (blobs themselves live in IndexedDB). */
  uploads: Record<string, number>;
  /** Times of wrong order lookups from this browser (the mock has one pseudo-IP). */
  lookupMisses: number[];
  /** emailOutcome / assistantOutcome: what the next decision email and the next assistant question do (dev panel, ?email=, ?assistant=); absent means the normal result. */
  settings: { scenario: Scenario; latency: "normal" | "fast"; emailOutcome?: EmailOutcome; assistantOutcome?: AssistantOutcome };
  /** Questions the assistant answered today, per shop (limit 30). Optional so a store saved before it still loads. */
  assistant_used?: Record<string, number>;
}

export const LIMITS = {
  beatTimeLimitS: 20,
  uploadGraceMs: 5_000,
  maxAttempts: 2,
  captureWindowMs: 30 * 60_000,
  lookupWindowMs: 10 * 60_000,
  lookupMaxMisses: 5,
  frameMaxBytes: 1_500_000,
  framesPerBeat: 3,
  handoffTtlMs: 10 * 60_000,
  verdictLatencyMs: { normal: 20_000, fast: 2_000 },
  /** (P1) EXTRA_BEAT_WINDOW_S of the API: 10 minutes from the first verdict. */
  extraWindowMs: 10 * 60_000,
  /** (P1) The pipeline issues extra beats only when the session has at least this long left. */
  extraMinSessionLeftMs: 60_000,
} as const;

export const iso = (ms: number): string => new Date(ms).toISOString();

const CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";

/** ULID-shaped id: 10 time chars + 16 random chars (Crockford base32). */
export function newUlid(ctx: Ctx): string {
  let t = ctx.now;
  let time = "";
  for (let i = 0; i < 10; i++) {
    time = CROCKFORD[t % 32] + time;
    t = Math.floor(t / 32);
  }
  let rand = "";
  for (let i = 0; i < 16; i++) rand += CROCKFORD[Math.floor(ctx.rng.next() * 32)];
  return time + rand;
}

export function randomToken(ctx: Ctx, length: number, alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"): string {
  let out = "";
  for (let i = 0; i < length; i++) out += alphabet[Math.floor(ctx.rng.next() * alphabet.length)];
  return out;
}

export function absUrl(ctx: Ctx, path: string): string {
  return /^https?:\/\//.test(path) ? path : `${ctx.origin}${path.startsWith("/") ? "" : "/"}${path}`;
}

export function findShop(state: MockState, shopId: string): MockShop {
  const shop = state.shops.find((s) => s.shop_id === shopId);
  if (!shop) throw new MockError(404, "shop_not_found", "Không tìm thấy shop này. Bạn kiểm tra lại link hoặc mã QR của shop.");
  return shop;
}

export function addLog(req: MockRequest, ctx: Ctx, actor: LogEntry["actor"], action: LogEntry["action"], detail_vi: string): void {
  req.log.push({ at: iso(ctx.now), actor, action, detail_vi });
}

/** Worst first (docs/contracts/api.md §5, endpoint 13). */
const LABEL_ORDER: RequestLabel[] = ["suspected_fake", "need_more_evidence", "not_photo_verified", "trusted"];

/** The request label is the worst item label; null until every item has one. */
export function requestLabel(req: MockRequest): RequestLabel | null {
  if (req.items.some((i) => i.label === null)) return null;
  return LABEL_ORDER.find((l) => req.items.some((i) => i.label === l)) ?? null;
}

/** The request score is the lowest item score; null until every item has a label. */
export function requestScore(req: MockRequest): number | null {
  if (requestLabel(req) === null) return null;
  const scores = req.items.flatMap((i) => (i.trust_score === null ? [] : [i.trust_score]));
  return scores.length ? Math.min(...scores) : null;
}

/** Items that need photos: groups (a) and (b). */
export const photoItems = (req: MockRequest): MockRequestItem[] => req.items.filter((i) => i.group !== "not_verifiable");
