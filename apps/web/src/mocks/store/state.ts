import type {
  CaptureMeta,
  DefectType,
  FrameOutcome,
  HintCode,
  RefundReason,
  StepKind,
  StepParams,
  StepStatus,
  Verdict,
} from "@refundguard/contracts/types";
import type { S } from "@/api/client";

export const SCENARIOS = [
  "all_pass",
  "wrong_code_twice",
  "late_frame",
  "service_busy_once",
  "duplicate",
  "no_reference",
  "analysis_failed",
  "batch_alert",
] as const;
export type Scenario = (typeof SCENARIOS)[number];

/** Mirrors the `.env.bff` defaults (docs/06). */
export const LIMITS = {
  uploadGraceMs: 3_000,
  maxStepAttempts: 2,
  maxChallenges: 3,
  idleTimeoutMs: 15 * 60_000,
  emailRatePerHour: 5,
  maxUploadBytes: 2_097_152,
  maxReferenceBytes: 5 * 1024 * 1024,
} as const;

export interface Settings {
  scenario: Scenario;
  checkLatencyMs: [number, number];
  verdictLatencyMs: [number, number];
  clockOffsetMs: number;
}

export interface SellerRec {
  id: string;
  shopName: string;
  shopSlug: string;
  email: string;
  password: string;
}

export interface ProductRec {
  id: string;
  sellerId: string;
  sku: string;
  name: string;
  description: string;
  isActive: boolean;
  referenceSource: S<"ReferenceSource"> | null;
  /** `url` is a static asset or `idb:<imageId>` for uploads (resolved by handlers). */
  images: { id: string; url: string }[];
}

export interface RequestRec {
  id: string;
  code: string;
  sellerId: string;
  productId: string;
  orderCode: string;
  email: string;
  reason: RefundReason;
  description: string;
  status: S<"RequestStatus">;
  trackingToken: string;
  challengeCount: number;
  activeChallengeId: string | null;
  sellerMessage: string | null;
  decision: S<"Decision"> | null;
  createdAt: number;
  /** Set when a challenge completes; the verdict materializes lazily once `now >= verdictReadyAt`. */
  verdictReadyAt: number | null;
  /** Scenario in force when the last challenge completed (so later dev-panel changes don't rewrite history). */
  scenarioAtSubmit: Scenario | null;
  verdictId: string | null;
}

export interface ChallengeRec {
  id: string;
  requestId: string;
  attemptNo: number;
  status: S<"ChallengeStatus">;
  seed: string;
  lastActivityAt: number;
  checks: number;
}

export interface StepRec {
  id: string;
  challengeId: string;
  index: number;
  kind: StepKind;
  params: StepParams;
  instructionVi: string;
  timeLimitS: number;
  status: StepStatus;
  attempts: number;
  issuedAt: number | null;
  deadlineAt: number | null;
  /** A non-pass frame was received: the next `next-step` reissues (new params unless `keepParams`). */
  awaitingRetry: boolean;
  keepParams: boolean;
}

export interface FrameRec {
  id: string;
  stepId: string;
  attemptNo: number;
  params: StepParams;
  outcome: FrameOutcome;
  hintCode: HintCode | null;
  issuedAt: number;
  receivedAt: number;
  captureMeta: CaptureMeta | null;
  /** Image stored in IndexedDB under the frame id. */
  hasImage: boolean;
  /** Seeded frames point at a bundled placeholder instead. */
  staticUrl?: string;
}

export interface VerdictRec {
  id: string;
  requestId: string;
  payload: Verdict;
}

export interface BatchAlertRec {
  id: string;
  sellerId: string;
  productId: string;
  defectType: DefectType;
  requestIds: string[];
  windowStart: number;
  status: S<"BatchAlertStatus">;
}

export interface MockState {
  version: 3;
  settings: Settings;
  sellers: SellerRec[];
  products: ProductRec[];
  requests: RequestRec[];
  challenges: ChallengeRec[];
  steps: StepRec[];
  frames: FrameRec[];
  verdicts: VerdictRec[];
  batchAlerts: BatchAlertRec[];
  rateLog: { email: string; at: number }[];
  /** Stands in for the rg_buyer / rg_seller cookies. */
  session: { buyerRequestIds: string[]; sellerId: string | null };
  lastCaptureMeta: CaptureMeta | null;
}

export class MockError extends Error {
  constructor(
    readonly status: number,
    readonly code: S<"ErrorCode">,
    message: string,
    readonly details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

export const DEFAULT_SETTINGS: Settings = {
  scenario: "all_pass",
  checkLatencyMs: [2000, 3000],
  verdictLatencyMs: [20000, 30000],
  clockOffsetMs: 0,
};
