import type {
  ApiErrorCode,
  ApiErrorDetails,
  BeatAttemptOutcome,
  BeatParams,
  BeatStatus,
  CaptureMeta,
  ComplaintGroup,
  DecisionView,
  LogEntry,
  RequestLabel,
  RequestStatus,
  Verdict,
  WrongItemKind,
} from "@refundguard/contracts/types";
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
  password: string;
  is_demo: boolean;
  failed_logins: number[];
}

export interface MockProduct {
  product_id: string;
  shop_id: string;
  name: string;
  /** Paths under the web origin (mock assets) or blob keys of uploaded images. */
  images: { image_id: string; path: string }[];
  created_at: string;
  is_sample: boolean;
}

export interface MockOrder {
  shop_id: string;
  order_code: string;
  items: { product_id: string; product_name: string }[];
  order_value_vnd: number | null;
  created_at: string;
  is_trial: boolean;
  /** product_id → active request_id (docs/contracts/data.md, table `orders`). */
  active_requests: Record<string, string>;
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
  template_id: string;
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

export interface MockRequest {
  request_id: string;
  shop_id: string;
  order_code: string;
  product_id: string;
  product_name: string;
  buyer: { full_name: string; phone: string };
  complaint_text: string;
  created_at: string;
  group: ComplaintGroup;
  wrong_item_kind: WrongItemKind | null;
  damage_location_vi: string | null;
  status: RequestStatus;
  label: RequestLabel | null;
  trust_score: number | null;
  verdict: Verdict | null;
  decision: DecisionView | null;
  frames_deleted: boolean;
  is_sample: boolean;
  scenario: Scenario;
  assess_ready_at: number | null;
  log: LogEntry[];
}

export interface MockState {
  version: 2;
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
  settings: { scenario: Scenario; latency: "normal" | "fast" };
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
