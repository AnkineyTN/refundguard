import type { HardRule, Signal, Verdict, VerdictLabel } from "@refundguard/contracts/types";
import trustedExample from "../../../../../contracts/examples/valid/verdict.trusted.json";
import { addLog, iso, type Ctx, type MockRequest, type MockState, type Scenario } from "./state";

/**
 * Mock verdicts start from contracts/examples/valid/verdict.trusted.json and change only what each scenario
 * needs. TEMPORARY: scores are placeholders until A4 fixes weights and label thresholds in docs/contracts/ai.md.
 */
const base = trustedExample as unknown as Verdict;

interface Variant {
  label: VerdictLabel;
  trust_score: number;
  suggested_action: Verdict["suggested_action"];
  summary_vi: string;
  hard_rules: HardRule[];
  signals: Partial<Record<Signal["key"], Pick<Signal, "status" | "explanation_vi">>>;
}

const VARIANTS: Record<Exclude<Scenario, "not_verifiable" | "assess_failed">, Variant | null> = {
  all_pass: null,
  service_busy_once: null,
  late_frame: {
    label: "trusted",
    trust_score: 86,
    suggested_action: "refund",
    summary_vi: "Bằng chứng nhất quán; nhịp 2 lần đầu quá giờ nhưng lần chụp lại đạt.",
    hard_rules: [],
    signals: { capture_integrity: { status: "unclear", explanation_vi: "Nhịp 2 lần đầu gửi quá hạn giờ; lần chụp lại đúng giờ." } },
  },
  wrong_item: {
    label: "trusted",
    trust_score: 81,
    suggested_action: "refund",
    summary_vi: "Món trong khung hình khác ảnh gốc đúng ở màu người mua nêu.",
    hard_rules: [],
    signals: { reference_match: { status: "pass", explanation_vi: "Món nhận được khác màu so với ảnh gốc của shop, đúng như lời khiếu nại." } },
  },
  wrong_gesture_twice: {
    label: "need_more_evidence",
    trust_score: 47,
    suggested_action: "request_more_evidence",
    summary_vi: "Nhịp 1 không đạt sau 2 lần chụp nên chưa đủ căn cứ.",
    hard_rules: [{ code: "challenge_failed", message_vi: "Nhịp 1 không đạt sau 2 lần chụp." }],
    signals: { challenge_compliance: { status: "fail", explanation_vi: "Nhịp 1 sai số ngón tay ở cả 2 lần chụp." } },
  },
  virtual_camera: {
    label: "suspected_fake",
    trust_score: 18,
    suggested_action: "human_review",
    summary_vi: "Khung hình đến từ camera ảo; không thể xác thực bằng chứng.",
    hard_rules: [{ code: "virtual_camera", message_vi: "Nhãn thiết bị camera cho thấy camera ảo (OBS Virtual Camera)." }],
    signals: { capture_integrity: { status: "fail", explanation_vi: "Nhãn camera là \"OBS Virtual Camera\", không phải camera của điện thoại." } },
  },
};

export function buildVerdict(req: MockRequest, scenario: Scenario): Verdict {
  const v: Verdict = structuredClone(base);
  v.request_id = req.request_id;
  for (const k of ["refund", "reject", "request_more_evidence"] as const) {
    v.reply_drafts[k] = v.reply_drafts[k].replaceAll("DH-7K2Q9M", req.order_code);
  }
  v.evidence_images = v.evidence_images.map((e) => ({ ...e, s3_key: e.s3_key.replace("01KB2Y3J6Q8W4N5T7V9XAC0DEF", req.request_id) }));
  const variant = scenario in VARIANTS ? VARIANTS[scenario as keyof typeof VARIANTS] : null;
  if (variant) {
    v.label = variant.label;
    v.trust_score = variant.trust_score;
    v.suggested_action = variant.suggested_action;
    v.summary_vi = variant.summary_vi;
    v.hard_rules = variant.hard_rules;
    v.signals = v.signals.map((s) => ({ ...s, ...(variant.signals[s.key] ?? {}) }));
  }
  return v;
}

/** Applies verdicts whose (mock) assessment time has passed. Call before reading requests. */
export function settle(state: MockState, ctx: Ctx): void {
  for (const req of Object.values(state.requests)) {
    if (req.status !== "assessing" || req.assess_ready_at === null || ctx.now < req.assess_ready_at) continue;
    req.assess_ready_at = null;
    if (req.scenario === "assess_failed") {
      req.status = "needs_human";
      addLog(req, ctx, "system", "assessment_failed", "Thẩm định tự động lỗi; chờ người bán xem.");
      continue;
    }
    req.verdict = buildVerdict(req, req.scenario);
    req.status = "ready";
    req.label = req.verdict.label;
    req.trust_score = req.verdict.trust_score;
    addLog(req, ctx, "agent", "assessment_ready", `Kết luận: ${req.verdict.summary_vi}`);
  }
}

export { iso };
