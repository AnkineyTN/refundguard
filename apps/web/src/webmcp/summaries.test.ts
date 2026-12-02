import type { Order, RequestDetail, RequestList } from "@refundguard/contracts/types";
import { describe, expect, it } from "vitest";
import { LIST_LIMIT, latestEmail, maskPersonal, summarizeOrders, summarizeRequestDetail, summarizeRequests } from "./summaries";

describe("maskPersonal", () => {
  it.each([
    ["liên hệ a.b@gmail.com nhé", "liên hệ [đã ẩn] nhé"],
    ["gọi 0912345678 gấp", "gọi [đã ẩn] gấp"],
    ["gọi 0912 345 678 gấp", "gọi [đã ẩn] gấp"],
    ["số +84 912 345 678", "số [đã ẩn]"],
    ["giá 1.500.000 đồng, 2 cái", "giá 1.500.000 đồng, 2 cái"],
    ["Bình bị mẻ ở miệng", "Bình bị mẻ ở miệng"],
  ])("%s", (text, expected) => expect(maskPersonal(text)).toBe(expected));
});

const summary = (n: number) => ({
  request_id: `R${n}`,
  created_at: "2026-12-02T00:00:00Z",
  order_code: "DH-AAAAAA",
  items: [{ item_id: "i1", product_id: "P", product_name: "Bình", price_vnd: 1, quantity: 1, line_value_vnd: 1, group: "physical_damage", label: null, trust_score: null, decision: null }],
  status: "ready",
  label: null,
  trust_score: null,
  product_mismatch: false,
  is_sample: false,
});

describe("lists", () => {
  it("cut at 50 and report the total", () => {
    const list = { items: Array.from({ length: 70 }, (_, n) => summary(n)) } as unknown as RequestList;
    const out = summarizeRequests(list);
    expect(out.total).toBe(70);
    expect(out.requests).toHaveLength(LIST_LIMIT);
    expect(out.requests[0]).not.toHaveProperty("is_sample");
    expect(out.requests[0]!.items[0]).not.toHaveProperty("group");
  });

  it("orders keep only code, date, trial, has_requests, total and name/quantity per line", () => {
    const order = {
      order_code: "DH-AAAAAA",
      items: [{ item_id: "i1", product_id: "P", product_name: "Bình", price_vnd: 5, quantity: 2, line_value_vnd: 10 }],
      order_value_vnd: 10,
      created_at: "t",
      is_trial: false,
      has_requests: true,
      active_requests: [{ request_id: "R", item_id: "i1", status: "ready", label: null }],
    } as unknown as Order;
    expect(summarizeOrders({ items: [order] }).orders[0]).toEqual({
      order_code: "DH-AAAAAA",
      created_at: "t",
      is_trial: false,
      has_requests: true,
      order_value_vnd: 10,
      items: [{ product_name: "Bình", quantity: 2 }],
    });
  });
});

describe("request detail and emails", () => {
  const email = (status: string, error_vi: string | null = null) => ({ email_id: "e", created_at: "t", item_ids: ["i1"], status, error_vi, subject: "s", body_text: "SECRET BODY", sent_at: null });
  const detail = (emails: unknown): RequestDetail =>
    ({
      request_id: "R",
      order: { order_code: "DH-AAAAAA", order_value_vnd: 1 },
      status: "ready",
      label: null,
      trust_score: null,
      buyer: { full_name: "Lê Thị Hoa", email: "hoa@x.vn" },
      items: [],
      capture: [{ role: "overview" }],
      log: [{ detail_vi: "log" }],
      emails,
    }) as unknown as RequestDetail;

  it("never carries the buyer, the capture, the log or an email body", () => {
    const text = JSON.stringify(summarizeRequestDetail(detail([email("sent")])));
    for (const secret of ["Lê Thị Hoa", "hoa@x.vn", "SECRET BODY", "capture", "log"]) expect(text).not.toContain(secret);
    expect(summarizeRequestDetail(detail([email("sent")])).emails).toEqual([{ status: "sent", item_ids: ["i1"] }]);
  });

  it("latestEmail: not_sent without a record, error_vi only for failed", () => {
    expect(latestEmail(detail(null))).toEqual({ status: "not_sent" });
    expect(latestEmail(detail([email("sent"), email("failed", "Chưa gửi được email.")]))).toEqual({ status: "failed", error_vi: "Chưa gửi được email." });
    expect(latestEmail(detail([email("not_sent", "Chế độ thử")]))).toEqual({ status: "not_sent" });
  });
});
