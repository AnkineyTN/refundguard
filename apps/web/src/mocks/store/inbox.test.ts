import { describe, expect, it } from "vitest";
import { contractErrors } from "@/lib/contracts";
import { decide, deleteFrames, listRequests, reopen, requestDetail } from "./inbox";
import { lookupOrder } from "./lookup";
import { createRequest } from "./request";
import { fixture } from "./testkit";

const SHOP = "k7m4q2xa";
const SAMPLE = "01KB30B4C6D8E0F2G4H6J8K0M2";
const body = (complaint = "Bình bị mẻ miệng.", item_id = "i1") => ({
  order_code: "DH-7K2Q9M",
  buyer_name: "Minh",
  buyer_email: "minh@example.com",
  consent: true as const,
  items: [{ item_id, complaint_text: complaint }],
});

describe("request inbox", () => {
  it("lists photo requests by risk and keeps not_photo_verified in its own tab", () => {
    const { state, ctx } = fixture();
    createRequest(state, ctx, SHOP, body());
    createRequest(state, ctx, SHOP, body("Shop giao thiếu một sản phẩm.", "i2"));
    const main = listRequests(state, ctx, SHOP, {});
    expect(contractErrors("request_list", main)).toEqual([]);
    expect(main.items.map((r) => r.status)).toEqual(["ready", "capturing"]);
    expect(main.items.some((r) => r.label === "not_photo_verified")).toBe(false);
    const c = listRequests(state, ctx, SHOP, { label: "not_photo_verified" });
    expect(c.items).toHaveLength(1);
    expect(c.items[0]).toMatchObject({ label: "not_photo_verified", trust_score: null, items: [{ group: "not_verifiable" }] });
    expect(listRequests(state, ctx, SHOP, { status: "capturing" }).items).toHaveLength(1);
  });

  it("sorts needs_human, suspected_fake, need_more_evidence, trusted, then lower score first", () => {
    const { state, ctx } = fixture();
    const mk = (status: string, label: string | null, score: number | null) => {
      const id = createRequest(state, ctx, SHOP, body("Bình bị mẻ miệng.", "i2")).requestId;
      Object.assign(state.requests[id]!, { status });
      Object.assign(state.requests[id]!.items[0]!, { label, trust_score: score });
      state.orders[0]!.active_requests = {};
      ctx.now += 1000;
      return id;
    };
    const a = mk("ready", "trusted", 70);
    const b = mk("needs_human", null, null);
    const c = mk("ready", "suspected_fake", 20);
    const d = mk("ready", "trusted", 60);
    const order = listRequests(state, ctx, SHOP, {}).items.map((r) => r.request_id);
    expect(order.slice(0, 4)).toEqual([b, c, d, a]);
  });

  it("detail matches the contract and exposes per-beat frames", () => {
    const { state, ctx } = fixture();
    const d = requestDetail(state, ctx, SHOP, SAMPLE);
    expect(contractErrors("request_detail", d)).toEqual([]);
    expect(d.buyer).toEqual({ full_name: "Lê Thị Hoa", email: "hoa.le@example.com" });
    expect(d.items).toHaveLength(1);
    expect(d.items[0]!.evidence_images.length).toBeGreaterThan(0);
    expect(d.capture.map((b) => b.role)).toEqual(["overview", "closeup", "rotate"]);
  });

  it("another shop's request is not_found", () => {
    const { state, ctx } = fixture();
    expect(() => requestDetail(state, ctx, "zzzzzzzz", SAMPLE)).toThrow(expect.objectContaining({ code: "shop_not_found" }));
    state.shops.push({ ...state.shops[0]!, shop_id: "abcdefgh", phone: "0900000000" });
    expect(() => requestDetail(state, ctx, "abcdefgh", SAMPLE)).toThrow(expect.objectContaining({ status: 404, code: "not_found" }));
  });
});

describe("decisions", () => {
  it("decision disabled until verdict or needs_human", () => {
    const { state, ctx } = fixture();
    const id = createRequest(state, ctx, SHOP, body()).requestId;
    const one = (decision: "refund" | "reject", note: string | null) => ({ items: [{ item_id: "i1", decision, note }] });
    expect(() => decide(state, ctx, SHOP, id, one("refund", null))).toThrow(expect.objectContaining({ status: 409, code: "invalid_state" }));
    const d = decide(state, ctx, SHOP, SAMPLE, one("refund", "Đã chuyển khoản"));
    expect(contractErrors("request_detail", d)).toEqual([]);
    expect(d.items[0]!.decision).toMatchObject({ decision: "refund", note: "Đã chuyển khoản" });
  });

  it("an item is decided once: a second decision is 409 already_decided, nothing changes and no email is made (F5)", () => {
    const { state, ctx } = fixture();
    const one = (decision: "refund" | "reject", note: string | null) => ({ items: [{ item_id: "i1", decision, note }] });
    decide(state, ctx, SHOP, SAMPLE, one("refund", "Đã chuyển khoản"));
    const before = JSON.stringify(state.requests[SAMPLE]);
    expect(() => decide(state, ctx, SHOP, SAMPLE, one("reject", "Đổi ý"))).toThrow(
      expect.objectContaining({ status: 409, code: "already_decided", messageVi: "Sản phẩm này đã có quyết định. Muốn đổi, hãy mở lại yêu cầu." }),
    );
    expect(JSON.stringify(state.requests[SAMPLE])).toBe(before);
    expect(state.requests[SAMPLE]!.emails).toHaveLength(1);
  });

  it("a call with a decided item and an undecided one writes nothing; the undecided one can be decided alone (F5)", () => {
    const { state, ctx } = fixture();
    const id = createRequest(state, ctx, SHOP, {
      ...body(),
      items: [
        { item_id: "i1", complaint_text: "Bình bị mẻ miệng." },
        { item_id: "i2", complaint_text: "Tai nghe bị mẻ vỏ." },
      ],
    }).requestId;
    state.requests[id]!.status = "ready";
    decide(state, ctx, SHOP, id, { items: [{ item_id: "i1", decision: "refund", note: null }] });
    const both = { items: [{ item_id: "i2", decision: "reject" as const, note: null }, { item_id: "i1", decision: "reject" as const, note: null }] };
    expect(() => decide(state, ctx, SHOP, id, both)).toThrow(expect.objectContaining({ status: 409, code: "already_decided" }));
    expect(state.requests[id]!.items[1]!.decision).toBeNull();
    expect(state.requests[id]!.emails).toHaveLength(1);
    const d = decide(state, ctx, SHOP, id, { items: [{ item_id: "i2", decision: "reject", note: null }] });
    expect(d.items.map((i) => i.decision?.decision)).toEqual(["refund", "reject"]);
    expect(d.emails).toHaveLength(2);
  });

  it("a repeated or unknown item_id is 400 validation_failed", () => {
    const { state, ctx } = fixture();
    const dup = { items: [{ item_id: "i1", decision: "refund" as const, note: null }, { item_id: "i1", decision: "reject" as const, note: null }] };
    expect(() => decide(state, ctx, SHOP, SAMPLE, dup)).toThrow(expect.objectContaining({ status: 400, code: "validation_failed" }));
    expect(() => decide(state, ctx, SHOP, SAMPLE, { items: [{ item_id: "i7", decision: "refund", note: null }] })).toThrow(
      expect.objectContaining({ status: 400, code: "validation_failed" }),
    );
  });

  it("request label is the worst item label, score the lowest item score", () => {
    const { state, ctx } = fixture();
    const id = createRequest(state, ctx, SHOP, {
      ...body(),
      items: [
        { item_id: "i1", complaint_text: "Bình bị mẻ miệng." },
        { item_id: "i2", complaint_text: "Shop giao thiếu một sản phẩm." },
      ],
    }).requestId;
    const r = state.requests[id]!;
    expect(listRequests(state, ctx, SHOP, {}).items.find((x) => x.request_id === id)).toMatchObject({ label: null, trust_score: null });
    Object.assign(r, { status: "ready" });
    Object.assign(r.items[0]!, { label: "trusted", trust_score: 88 });
    expect(listRequests(state, ctx, SHOP, {}).items.find((x) => x.request_id === id)).toMatchObject({ label: "not_photo_verified", trust_score: 88 });
    expect(listRequests(state, ctx, SHOP, { label: "trusted" }).items.map((x) => x.request_id)).toContain(id);
  });

  it("order_code= lists only that order's requests, newest first, in any spelling of the code", () => {
    const { state, ctx } = fixture();
    const first = createRequest(state, ctx, SHOP, body("Bình bị mẻ miệng.")).requestId;
    ctx.now += 60_000;
    // A group (c) request is listed too: the order tab shows every submission of the order.
    const second = createRequest(state, ctx, SHOP, body("Shop giao thiếu một sản phẩm.", "i2")).requestId;
    const other = createRequest(state, ctx, SHOP, {
      order_code: "DH-CUP2X2",
      buyer_name: "Minh",
      buyer_email: "minh@example.com",
      consent: true as const,
      items: [{ item_id: "i1", complaint_text: "Cốc bị nứt ở quai." }],
    }).requestId;
    const mine = listRequests(state, ctx, SHOP, { order_code: " dh-7k2q9m " });
    expect(contractErrors("request_list", mine)).toEqual([]);
    expect(mine.items.map((r) => r.request_id)).toEqual([second, first]);
    expect(listRequests(state, ctx, SHOP, { order_code: "DH-TRIAL2" }).items.map((r) => r.request_id)).toEqual([SAMPLE]);
    expect(listRequests(state, ctx, SHOP, { order_code: "DH-CUP2X2" }).items.map((r) => r.request_id)).toEqual([other]);
    expect(listRequests(state, ctx, SHOP, { order_code: "DH-3P8XWA" }).items).toEqual([]);
    expect(listRequests(state, ctx, SHOP, { order_code: "DH-NOPE00" }).items).toEqual([]);
    expect(listRequests(state, ctx, SHOP, { order_code: "DH-7K2Q9M", status: "capturing" }).items.map((r) => r.request_id)).toEqual([first]);
  });

  it("every item of a summary and of a detail carries quantity and line_value_vnd", () => {
    const { state, ctx } = fixture();
    const id = createRequest(state, ctx, SHOP, {
      order_code: "DH-CUP2X2",
      buyer_name: "Minh",
      buyer_email: "minh@example.com",
      consent: true as const,
      items: [{ item_id: "i1", complaint_text: "Cốc bị nứt ở quai." }],
    }).requestId;
    const row = listRequests(state, ctx, SHOP, { order_code: "DH-CUP2X2" }).items[0]!;
    expect(row.items).toMatchObject([{ product_name: "Cốc gốm men lam", price_vnd: 120_000, quantity: 2, line_value_vnd: 240_000 }]);
    const d = requestDetail(state, ctx, SHOP, id);
    expect(contractErrors("request_detail", d)).toEqual([]);
    expect(d.items[0]).toMatchObject({ quantity: 2, line_value_vnd: 240_000 });
    expect(d.order.order_value_vnd).toBe(890_000);
  });

  it("reopen frees the product for a new buyer request", () => {
    const { state, ctx } = fixture();
    const trial = () => lookupOrder(state, ctx, SHOP, "DH-TRIAL2").items.find((p) => p.product_name === "Bình gốm men lam")!;
    expect(trial().has_active_request).toBe(true);
    const r = reopen(state, ctx, SHOP, SAMPLE);
    expect(r.status).toBe("reopened");
    expect(trial().has_active_request).toBe(false);
    expect(() => reopen(state, ctx, SHOP, SAMPLE)).toThrow(expect.objectContaining({ code: "invalid_state" }));
  });

  describe("\"Yêu cầu thêm bằng chứng\" opens the product again (C2h)", () => {
    const trialLine = (state: Parameters<typeof lookupOrder>[0], ctx: Parameters<typeof lookupOrder>[1]) => lookupOrder(state, ctx, SHOP, "DH-TRIAL2").items[0]!;
    const one = (decision: "refund" | "reject" | "request_more_evidence") => ({ items: [{ item_id: "i1", decision, note: null }] });

    it("frees only that line, keeps the request's status, logs it, and the product can be picked again", () => {
      const { state, ctx } = fixture();
      expect(trialLine(state, ctx).has_active_request).toBe(true);
      const d = decide(state, ctx, SHOP, SAMPLE, one("request_more_evidence"));
      expect(contractErrors("request_detail", d)).toEqual([]);
      expect(d.status).toBe(state.requests[SAMPLE]!.status);
      expect(d.status).not.toBe("reopened");
      expect(trialLine(state, ctx).has_active_request).toBe(false);
      expect(d.log.filter((l) => l.action === "decision_recorded").at(-1)?.detail_vi).toBe("Người bán chọn Xin thêm bằng chứng cho Bình gốm men lam. Sản phẩm được mở lại để người mua gửi yêu cầu mới.");
    });

    it("refund and reject keep the lock; in one call only the more-evidence line opens", () => {
      const { state, ctx } = fixture();
      const id = createRequest(state, ctx, SHOP, {
        ...body(),
        items: [
          { item_id: "i1", complaint_text: "Bình bị mẻ miệng." },
          { item_id: "i2", complaint_text: "Tai nghe bị mẻ vỏ." },
        ],
      }).requestId;
      state.requests[id]!.status = "ready";
      const has = (item_id: string) => lookupOrder(state, ctx, SHOP, "DH-7K2Q9M").items.find((p) => p.item_id === item_id)!.has_active_request;
      decide(state, ctx, SHOP, id, { items: [{ item_id: "i1", decision: "refund", note: null }, { item_id: "i2", decision: "request_more_evidence", note: null }] });
      expect(has("i1")).toBe(true);
      expect(has("i2")).toBe(false);
      expect(has("i1")).toBe(true);
    });

    it("deciding it again is already_decided and the line stays open (F5)", () => {
      const { state, ctx } = fixture();
      decide(state, ctx, SHOP, SAMPLE, one("request_more_evidence"));
      expect(() => decide(state, ctx, SHOP, SAMPLE, one("refund"))).toThrow(expect.objectContaining({ status: 409, code: "already_decided" }));
      expect(trialLine(state, ctx).has_active_request).toBe(false);
    });

    it("the buyer's new request holds the lock; the old request cannot be decided again, so nothing frees it, and the order lists both newest first", () => {
      const { state, ctx } = fixture();
      decide(state, ctx, SHOP, SAMPLE, one("request_more_evidence"));
      ctx.now += 60_000;
      const again = createRequest(state, ctx, SHOP, {
        order_code: "DH-TRIAL2",
        buyer_name: "Lê Thị Hoa",
        buyer_email: "hoa.le@example.com",
        consent: true as const,
        items: [{ item_id: "i1", complaint_text: "Bình vẫn bị mẻ miệng." }],
      }).requestId;
      expect(trialLine(state, ctx).has_active_request).toBe(true);
      expect(() => decide(state, ctx, SHOP, SAMPLE, one("request_more_evidence"))).toThrow(expect.objectContaining({ code: "already_decided" }));
      expect(trialLine(state, ctx).has_active_request).toBe(true);
      expect(state.orders.find((o) => o.order_code === "DH-TRIAL2")!.active_requests["i1"]).toBe(again);
      const list = listRequests(state, ctx, SHOP, { order_code: "DH-TRIAL2" });
      expect(contractErrors("request_list", list)).toEqual([]);
      expect(list.items.map((r) => r.request_id)).toEqual([again, SAMPLE]);
    });

    it("the 'request more evidence' draft ends with the shop link when answered; the stored verdict is unchanged", () => {
      const { state, ctx } = fixture();
      const drafts = requestDetail(state, ctx, SHOP, SAMPLE).items[0]!.verdict!.reply_drafts;
      expect(drafts.request_more_evidence).toMatch(/ Link: \S+\/s\/k7m4q2xa$/);
      expect(drafts.refund).not.toContain("Link:");
      expect(drafts.reject).not.toContain("Link:");
      expect(state.requests[SAMPLE]!.items[0]!.verdict!.reply_drafts.request_more_evidence).not.toContain("Link:");
      // Asked twice, the link is not added twice.
      expect(requestDetail(state, ctx, SHOP, SAMPLE).items[0]!.verdict!.reply_drafts.request_more_evidence.match(/Link:/g)).toHaveLength(1);
    });
  });

  it("delete frames empties every attempt's frames", () => {
    const { state, ctx } = fixture();
    const d = deleteFrames(state, ctx, SHOP, SAMPLE);
    expect(d.frames_deleted).toBe(true);
    expect(d.capture.flatMap((b) => b.attempts.flatMap((a) => a.frames))).toEqual([]);
    expect(d.items[0]!.evidence_images.every((e) => e.slot.startsWith("reference"))).toBe(true);
  });
});
