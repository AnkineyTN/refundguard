import { describe, expect, it } from "vitest";
import { contractErrors } from "@/lib/contracts";
import { ASSISTANT_DAILY_LIMIT, answerAssistant, forcedAssistantError } from "./assistant";
import { createRequest } from "./request";
import { fixture } from "./testkit";

const SHOP = "k7m4q2xa";
const SAMPLE = "01KB30B4C6D8E0F2G4H6J8K0M2";
const ask = (message: string) => ({ message, history: [] });

describe("answerAssistant (mock of endpoint 32)", () => {
  it("answers in the shape of AssistantReply, citing only requests of the shop that have a verdict", () => {
    const { state, ctx } = fixture();
    const r = answerAssistant(state, ctx, SHOP, ask("Hồ sơ nào cần xem trước hôm nay?"));
    expect(contractErrors("assistant_reply", r)).toEqual([]);
    expect(r.cited_request_ids).toEqual([SAMPLE]);
    expect(r.steps.length).toBeGreaterThan(0);
    for (const id of r.cited_request_ids) expect(state.requests[id]!.shop_id).toBe(SHOP);
    expect(r.cited_request_ids.every((id) => r.answer_vi.includes(id))).toBe(true);
  });

  it("another shop sees none of this shop's requests", () => {
    const { state, ctx } = fixture();
    const r = answerAssistant(state, ctx, "otherxyz", ask("Hồ sơ nào cần xem trước?"));
    expect(r.cited_request_ids).toEqual([]);
    expect(r.answer_vi).toBe("Shop chưa có yêu cầu nào có kết luận để xem.");
    expect(contractErrors("assistant_reply", r)).toEqual([]);
  });

  it("'soạn' returns the stored reply draft of the verdict, as it is, for the decision the question names", () => {
    const { state, ctx } = fixture();
    const stored = state.requests[SAMPLE]!.items[0]!.verdict!.reply_drafts;
    const reject = answerAssistant(state, ctx, SHOP, ask("Soạn tin từ chối cho yêu cầu đó."));
    expect(reject.drafts).toEqual([{ request_id: SAMPLE, item_id: "i1", decision: "reject", text_vi: stored.reject }]);
    const more = answerAssistant(state, ctx, SHOP, ask("Soạn tin xin thêm ảnh."));
    expect(more.drafts[0]).toMatchObject({ decision: "request_more_evidence", text_vi: stored.request_more_evidence });
    expect(contractErrors("assistant_reply", more)).toEqual([]);
  });

  it("'tuần' answers with the week's numbers from a statistics step", () => {
    const { state, ctx } = fixture();
    const r = answerAssistant(state, ctx, SHOP, ask("Tuần này có bao nhiêu hồ sơ cần thêm bằng chứng?"));
    expect(r.steps.map((s) => s.tool)).toEqual(["get_stats"]);
    expect(r.answer_vi).toMatch(/Trong 7 ngày qua shop có \d+ yêu cầu/);
  });

  it("counts the questions: 29 left after the first, then 429 rate_limited once the 30 are used", () => {
    const { state, ctx } = fixture();
    expect(answerAssistant(state, ctx, SHOP, ask("Một")).messages_left_today).toBe(ASSISTANT_DAILY_LIMIT - 1);
    for (let n = 1; n < ASSISTANT_DAILY_LIMIT; n++) answerAssistant(state, ctx, SHOP, ask("Tiếp"));
    expect(() => answerAssistant(state, ctx, SHOP, ask("Câu thứ 31"))).toThrow(
      expect.objectContaining({ status: 429, code: "rate_limited", messageVi: "Hôm nay bạn đã hỏi đủ 30 câu." }),
    );
    // The count is per shop.
    expect(answerAssistant(state, ctx, "otherxyz", ask("Một")).messages_left_today).toBe(ASSISTANT_DAILY_LIMIT - 1);
  });

  it("finds a request the buyer just sent once it has a verdict, newest first", () => {
    const { state, ctx } = fixture();
    const id = createRequest(state, ctx, SHOP, {
      order_code: "DH-7K2Q9M",
      buyer_name: "Minh",
      buyer_email: "minh@example.com",
      consent: true,
      items: [{ item_id: "i1", complaint_text: "Bình bị mẻ miệng." }],
    }).requestId;
    expect(answerAssistant(state, ctx, SHOP, ask("Hồ sơ mới nhất?")).cited_request_ids).not.toContain(id);
    state.requests[id]!.items[0]!.verdict = state.requests[SAMPLE]!.items[0]!.verdict;
    ctx.now += 60_000;
    expect(answerAssistant(state, ctx, SHOP, ask("Hồ sơ mới nhất?")).cited_request_ids[0]).toBe(id);
  });
});

describe("forcedAssistantError", () => {
  it("maps the dev panel outcomes to the API's failures, and leaves the others to the handler", () => {
    const { ctx } = fixture();
    expect(forcedAssistantError("rate_limited", ctx)).toMatchObject({ status: 429, code: "rate_limited", messageVi: "Hôm nay bạn đã hỏi đủ 30 câu." });
    expect(forcedAssistantError("rate_limited", ctx)!.details.retry_after_s).toBeGreaterThan(0);
    expect(forcedAssistantError("daily_cap", ctx)).toMatchObject({ status: 503, code: "daily_cap_reached" });
    expect(forcedAssistantError("ai_unavailable", ctx)).toMatchObject({ status: 502, code: "ai_unavailable" });
    for (const o of ["ok", "slow", "network"] as const) expect(forcedAssistantError(o, ctx)).toBeNull();
  });
});
