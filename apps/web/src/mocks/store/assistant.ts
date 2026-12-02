import type { AssistantReply, AssistantReplyDraft, AssistantReplyStep, AssistantRequest, ItemId, SellerDecision } from "@refundguard/contracts/types";
import { LABEL_VI } from "@/lib/sellerLabels";
import { MockError, requestLabel, requestScore, type Ctx, type MockRequest, type MockState } from "./state";

/** What the next question does (dev panel, ?assistant=): an answer, or one of the failures of endpoint 32. */
export type AssistantOutcome = "ok" | "slow" | "rate_limited" | "daily_cap" | "ai_unavailable" | "network";

export const ASSISTANT_OUTCOMES: [AssistantOutcome, string][] = [
  ["ok", "Trả lời bình thường"],
  ["slow", "Chậm (20 giây)"],
  ["rate_limited", "429 hết 30 câu"],
  ["daily_cap", "503 chạm trần chi phí"],
  ["ai_unavailable", "502 AI không sẵn sàng"],
  ["network", "Lỗi mạng"],
];

/** RATE_ASSISTANT_PER_SHOP_DAY of the API. */
export const ASSISTANT_DAILY_LIMIT = 30;

// Same sentences as the API (services/api/app/assistant.py and errors.py).
const LIMIT_VI = `Hôm nay bạn đã hỏi đủ ${ASSISTANT_DAILY_LIMIT} câu.`;
const CAP_VI = "Hệ thống đã đạt giới hạn trong ngày. Bạn quay lại vào ngày mai nhé.";
const UNAVAILABLE_VI = "Hệ thống đang bận. Bạn thử gửi lại sau ít phút.";

const secondsToUtcMidnight = (now: number) => Math.max(1, Math.ceil((Date.UTC(new Date(now).getUTCFullYear(), new Date(now).getUTCMonth(), new Date(now).getUTCDate() + 1) - now) / 1000));

/** The failure a forced outcome stands for, or null when the question gets an answer (slow and network are the handler's). */
export function forcedAssistantError(outcome: AssistantOutcome, ctx: Ctx): MockError | null {
  if (outcome === "rate_limited") return new MockError(429, "rate_limited", LIMIT_VI, { retry_after_s: secondsToUtcMidnight(ctx.now) });
  if (outcome === "daily_cap") return new MockError(503, "daily_cap_reached", CAP_VI);
  if (outcome === "ai_unavailable") return new MockError(502, "ai_unavailable", UNAVAILABLE_VI);
  return null;
}

const plain = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").replace(/đ/g, "d").toLowerCase();

/** Requests of the shop with at least one verdict, newest first. */
function readable(state: MockState, shopId: string): MockRequest[] {
  return Object.values(state.requests)
    .filter((r) => r.shop_id === shopId && r.items.some((i) => i.verdict !== null))
    .sort((a, b) => b.created_at.localeCompare(a.created_at));
}

const lineOf = (r: MockRequest) => {
  const label = requestLabel(r);
  const score = requestScore(r);
  return `- Đơn ${r.order_code}, mã yêu cầu ${r.request_id}: ${label ? LABEL_VI[label] : "chưa có nhãn"}${score !== null ? `, điểm ${score}` : ""}.`;
};

function draftFor(r: MockRequest, decision: SellerDecision): AssistantReplyDraft | null {
  const item = r.items.find((i) => i.verdict !== null);
  if (!item?.verdict) return null;
  return { request_id: r.request_id, item_id: item.item_id as ItemId, decision, text_vi: item.verdict.reply_drafts[decision] };
}

/**
 * Endpoint 32 in the mock. It does not read the question: a few keywords pick the shape of the answer ("nghi" the
 * suspect requests, "soạn" a stored draft, "tuần" the week's numbers). The ids it cites are requests of the shop, and
 * a draft is the stored `reply_drafts` text of a verdict, as in the real API.
 */
export function answerAssistant(state: MockState, ctx: Ctx, shopId: string, body: AssistantRequest): AssistantReply {
  const used = state.assistant_used?.[shopId] ?? 0;
  if (used >= ASSISTANT_DAILY_LIMIT) throw new MockError(429, "rate_limited", LIMIT_VI, { retry_after_s: secondsToUtcMidnight(ctx.now) });
  state.assistant_used = { ...state.assistant_used, [shopId]: used + 1 };

  const q = plain(body.message);
  const all = readable(state, shopId);
  const steps: AssistantReplyStep[] = [];
  const drafts: AssistantReplyDraft[] = [];
  let cited: MockRequest[];
  let answer: string;

  if (q.includes("tuan") || q.includes("bao nhieu") || q.includes("thong ke")) {
    const week = Object.values(state.requests).filter((r) => r.shop_id === shopId && ctx.now - Date.parse(r.created_at) <= 7 * 86_400_000);
    const need = week.filter((r) => requestLabel(r) === "need_more_evidence");
    cited = need.slice(0, 3);
    steps.push({ tool: "get_stats", request_id: null, summary_vi: "Xem thống kê 7 ngày" });
    answer = `Trong 7 ngày qua shop có ${week.length} yêu cầu, ${need.length} yêu cầu mang nhãn ${LABEL_VI.need_more_evidence}.${cited.length ? `\n${cited.map(lineOf).join("\n")}` : ""}`;
  } else if (q.includes("nghi") || q.includes("soan") || q.includes("tin")) {
    const suspects = all.filter((r) => requestLabel(r) === "suspected_fake");
    const pool = suspects.length > 0 ? suspects : all.filter((r) => requestLabel(r) === "need_more_evidence");
    cited = (pool.length > 0 ? pool : all).slice(0, 2);
    steps.push({ tool: "list_requests", request_id: null, summary_vi: `Xem ${pool.length} yêu cầu nhãn ${suspects.length > 0 ? LABEL_VI.suspected_fake : LABEL_VI.need_more_evidence} trong 7 ngày qua` });
    for (const r of cited.slice(0, 1)) steps.push({ tool: "get_request", request_id: r.request_id, summary_vi: `Mở yêu cầu ${r.request_id}` });
    answer = cited.length
      ? `Đây là các yêu cầu bạn nên xem trước:\n${cited.map(lineOf).join("\n")}\nNghi giả luôn do bạn quyết định.`
      : "Shop chưa có yêu cầu nào có kết luận để xem.";
    if (q.includes("soan") || q.includes("tin")) {
      const decision: SellerDecision = q.includes("tu choi") ? "reject" : q.includes("them") ? "request_more_evidence" : "refund";
      const d = cited[0] ? draftFor(cited[0], decision) : null;
      if (d) drafts.push(d);
    }
  } else {
    cited = all.slice(0, 3);
    steps.push({ tool: "list_requests", request_id: null, summary_vi: `Xem ${cited.length} yêu cầu mới nhất` });
    answer = cited.length ? `Đây là ${cited.length} yêu cầu mới nhất của shop:\n${cited.map(lineOf).join("\n")}` : "Shop chưa có yêu cầu nào có kết luận để xem.";
  }

  return {
    answer_vi: answer,
    cited_request_ids: cited.map((r) => r.request_id),
    drafts,
    steps,
    messages_left_today: Math.max(0, ASSISTANT_DAILY_LIMIT - used - 1),
  };
}
