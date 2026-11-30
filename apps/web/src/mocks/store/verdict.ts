import type { EvidenceImage, HardRule, ImageSlot, Signal, Verdict, VerdictLabel } from "@refundguard/contracts/types";
import trustedExample from "../../../../../contracts/examples/valid/verdict.trusted.json";
import { frameKey } from "./session";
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

const VARIANTS: Record<Exclude<Scenario, "not_verifiable" | "assess_failed" | "duplicate_unit">, Variant | null> = {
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
};

/** duplicate_unit: the closeup of this unit shows the same object as the closeup of an earlier unit of that product. */
const DUPLICATE: Variant = {
  label: "suspected_fake",
  trust_score: 22,
  suggested_action: "human_review",
  summary_vi: "Cận cảnh món này trùng với cận cảnh của một đơn vị cùng sản phẩm: có thể cùng một chiếc được chụp hai lần.",
  hard_rules: [{ code: "duplicate_unit", message_vi: "Cận cảnh trùng với một đơn vị khác cùng sản phẩm trong yêu cầu." }],
  signals: { same_object: { status: "fail", explanation_vi: "Vết hỏng, hoa văn và nền giống hệt cận cảnh của đơn vị kia." } },
};

/** Best frame of a beat for this item: the middle frame of the passing (else last) attempt. */
function beatFrame(req: MockRequest, beat: MockBeat): string {
  const a = beat.attempts.find((x) => x.outcome === "pass") ?? beat.attempts[beat.attempts.length - 1];
  return a?.frame_keys[1] ?? frameKey(req.shop_id, req.request_id, beat.index, a?.attempt ?? 1, 1);
}

/** Image slots of one item (api.md §5, endpoint 14): overview, closeup, rotate, reference_1..3, sibling_1..3. */
function evidenceFor(req: MockRequest, item: MockRequestItem, session: MockSession | undefined, products: MockProduct[]): EvidenceImage[] {
  const out: EvidenceImage[] = [];
  const beats = session?.beats ?? [];
  const find = (role: MockBeat["role"], id: string) => beats.find((b) => b.role === role && b.item_ids.includes(id));
  for (const role of ["overview", "closeup", "rotate"] as const) {
    const beat = find(role, item.item_id);
    if (beat) out.push({ slot: role, s3_key: beatFrame(req, beat) });
  }
  const product = products.find((p) => p.product_id === item.product_id);
  product?.images.slice(0, 3).forEach((img, n) => out.push({ slot: `reference_${n + 1}` as ImageSlot, s3_key: `references/${req.shop_id}/${img.image_id}.jpg` }));
  const siblings = photoItems(req).filter((i) => i.product_id === item.product_id && i.item_id !== item.item_id);
  siblings.slice(0, 3).forEach((sib, n) => {
    const beat = find("closeup", sib.item_id);
    if (beat) out.push({ slot: `sibling_${n + 1}` as ImageSlot, s3_key: beatFrame(req, beat) });
  });
  return out;
}

/** The variant of one item: duplicate_unit applies to the later units of a product, the other scenarios to every item. */
function variantFor(req: MockRequest, item: MockRequestItem, scenario: Scenario): Variant | null {
  if (scenario === "duplicate_unit") {
    const units = photoItems(req);
    const n = units.findIndex((i) => i.item_id === item.item_id);
    return units.slice(0, n).some((i) => i.product_id === item.product_id) ? DUPLICATE : null;
  }
  return scenario in VARIANTS ? VARIANTS[scenario as keyof typeof VARIANTS] : null;
}

export function buildVerdict(req: MockRequest, item: MockRequestItem, session: MockSession | undefined, products: MockProduct[], scenario: Scenario): Verdict {
  const v: Verdict = structuredClone(base);
  v.request_id = req.request_id;
  v.item_id = item.item_id;
  for (const k of ["refund", "reject", "request_more_evidence"] as const) {
    v.reply_drafts[k] = v.reply_drafts[k].replaceAll("DH-7K2Q9M", req.order_code).replaceAll("chiếc bình", item.item_label);
  }
  v.evidence_images = evidenceFor(req, item, session, products);
  const slots = new Set(v.evidence_images.map((e) => e.slot));
  v.signals = v.signals.map((s) => ({ ...s, grid_refs: s.grid_refs.filter((g) => slots.has(g.image)) }));
  const variant = variantFor(req, item, scenario);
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
    const session = state.sessions[req.request_id];
    for (const item of photoItems(req)) {
      item.verdict = buildVerdict(req, item, session, state.products, req.scenario);
      item.label = item.verdict.label;
      item.trust_score = item.verdict.trust_score;
      addLog(req, ctx, "agent", "assessment_ready", `${item.item_label}: ${item.verdict.summary_vi}`);
    }
    req.status = "ready";
  }
}

export { iso };
