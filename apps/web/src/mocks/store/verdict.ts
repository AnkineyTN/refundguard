import type { EvidenceImage, HardRule, ImageSlot, Signal, Verdict, VerdictLabel } from "@refundguard/contracts/types";
import trustedExample from "../../../../../contracts/examples/valid/verdict.trusted.json";
import { endExtraPhase, expireCapture, frameKey, issueExtraBeats } from "./session";
import { addLog, iso, photoItems, type Ctx, type MockBeat, type MockProduct, type MockRequest, type MockRequestItem, type MockSession, type MockState, type Scenario } from "./state";

/**
 * Mock verdicts start from contracts/examples/valid/verdict.trusted.json and change only what each scenario
 * needs. Scores are fixed per scenario, not computed by the scoring formula of docs/contracts/ai.md.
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
    summary_vi: "Sản phẩm trong khung hình khác ảnh gốc đúng ở màu người mua nêu.",
    hard_rules: [],
    signals: { reference_match: { status: "pass", explanation_vi: "Sản phẩm nhận được khác màu so với ảnh gốc của shop, đúng như lời khiếu nại." } },
  },
  wrong_gesture_twice: {
    label: "need_more_evidence",
    trust_score: 47,
    suggested_action: "request_more_evidence",
    summary_vi: "Nhịp 1 (toàn cảnh) không đạt sau 2 lần chụp nên chưa đủ căn cứ.",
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
  extra_beat: {
    label: "need_more_evidence",
    trust_score: 55,
    suggested_action: "request_more_evidence",
    summary_vi: "Các nhịp đều đạt, nhưng chỗ hỏng chỉ thấy rõ ở một góc nên chưa chắc vết hỏng nhất quán.",
    hard_rules: [],
    signals: { damage_consistency: { status: "unclear", explanation_vi: "Chỗ hỏng chỉ thấy rõ ở cận cảnh; ảnh đổi góc không thấy rõ." } },
  },
};

/** (P1) Verdict after the reassessment of a line with its extra beat (mock: the extra beat settles the doubt). */
const REASSESSED: Variant = {
  label: "trusted",
  trust_score: 84,
  suggested_action: "refund",
  summary_vi: "Nhịp chụp thêm thấy rõ chỗ hỏng từ góc khác; bằng chứng nhất quán.",
  hard_rules: [],
  signals: { damage_consistency: { status: "pass", explanation_vi: "Ảnh chụp thêm thấy cùng vết hỏng từ một góc khác." } },
};

/** Best frame of a beat for this item: the middle frame of the passing (else last) attempt. */
function beatFrame(req: MockRequest, beat: MockBeat): string {
  const a = beat.attempts.find((x) => x.outcome === "pass") ?? beat.attempts[beat.attempts.length - 1];
  return a?.frame_keys[1] ?? frameKey(req.shop_id, req.request_id, beat.index, a?.attempt ?? 1, 1);
}

/**
 * Image slots of one item (api.md §5, endpoint 14): overview, closeup, rotate, reference_1..3. The sibling_1..3 slots
 * stay in the contract but are never produced: an order has no two lines of the same product (T03).
 */
function evidenceFor(req: MockRequest, item: MockRequestItem, session: MockSession | undefined, products: MockProduct[]): EvidenceImage[] {
  const out: EvidenceImage[] = [];
  const beats = session?.beats ?? [];
  const find = (role: MockBeat["role"], id: string) => beats.find((b) => b.role === role && b.item_ids.includes(id));
  for (const role of ["overview", "closeup", "rotate", "extra"] as const) {
    const beat = find(role, item.item_id);
    if (beat) out.push({ slot: role, s3_key: beatFrame(req, beat) });
  }
  const product = products.find((p) => p.product_id === item.product_id);
  product?.images.slice(0, 3).forEach((img, n) => out.push({ slot: `reference_${n + 1}` as ImageSlot, s3_key: `references/${req.shop_id}/${img.image_id}.jpg` }));
  return out;
}

/** The variant of every item for a scenario; null keeps the base (trusted) verdict. */
function variantFor(scenario: Scenario): Variant | null {
  return scenario in VARIANTS ? VARIANTS[scenario as keyof typeof VARIANTS] : null;
}

export function buildVerdict(
  req: MockRequest,
  item: MockRequestItem,
  session: MockSession | undefined,
  products: MockProduct[],
  scenario: Scenario,
  override?: Variant,
): Verdict {
  const v: Verdict = structuredClone(base);
  v.request_id = req.request_id;
  v.item_id = item.item_id;
  for (const k of ["refund", "reject", "request_more_evidence"] as const) {
    v.reply_drafts[k] = v.reply_drafts[k].replaceAll("DH-7K2Q9M", req.order_code).replaceAll("chiếc bình", item.item_label);
  }
  v.evidence_images = evidenceFor(req, item, session, products);
  const slots = new Set(v.evidence_images.map((e) => e.slot));
  v.signals = v.signals.map((s) => ({ ...s, grid_refs: s.grid_refs.filter((g) => slots.has(g.image)) }));
  const variant = override ?? variantFor(scenario);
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
    // (P1) The 10 minutes are checked before every read, like the API does (data.md "Hạn 10 phút").
    if (req.status === "awaiting_extra" && req.extra_deadline_at != null && ctx.now > req.extra_deadline_at) endExtraPhase(state, ctx, req, "expired");
    // (F3) The 30 minutes of the capture too: the request ends and its lines are free, without the buyer coming back.
    const capture = state.sessions[req.request_id];
    if (req.status === "capturing" && capture && ctx.now > capture.expires_at) expireCapture(state, ctx, capture);
    if (req.status !== "assessing" || req.assess_ready_at === null || ctx.now < req.assess_ready_at) continue;
    req.assess_ready_at = null;
    if (req.scenario === "assess_failed") {
      req.status = "needs_human";
      addLog(req, ctx, "system", "assessment_failed", "Thẩm định tự động lỗi; chờ người bán xem.");
      continue;
    }
    const session = state.sessions[req.request_id];
    if (req.reassess) {
      // Only the lines whose extra beat was photographed; the others keep their first verdict. Never a second extra beat.
      req.reassess = false;
      for (const item of photoItems(req)) {
        if (item.extra?.status !== "done") continue;
        item.verdict = buildVerdict(req, item, session, state.products, req.scenario, REASSESSED);
        item.label = item.verdict.label;
        item.trust_score = item.verdict.trust_score;
        addLog(req, ctx, "agent", "assessment_ready", `${item.item_label} (thẩm định lại): ${item.verdict.summary_vi}`);
      }
      req.status = "ready";
      continue;
    }
    for (const item of photoItems(req)) {
      item.verdict = buildVerdict(req, item, session, state.products, req.scenario);
      item.label = item.verdict.label;
      item.trust_score = item.verdict.trust_score;
      addLog(req, ctx, "agent", "assessment_ready", `${item.item_label}: ${item.verdict.summary_vi}`);
    }
    if (req.scenario === "extra_beat" && session && issueExtraBeats(state, ctx, req, session)) continue;
    req.status = "ready";
  }
}

export { iso };
