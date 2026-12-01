import type { Order, RequestLabel, RequestStatus } from "@refundguard/contracts/types";
import { describe, expect, it } from "vitest";
import { ordersByRisk, requestRisk } from "./orderRisk";

const order = (order_code: string, has_requests = true, created_at = "2026-11-30T08:00:00.000Z"): Order => ({
  order_code,
  items: [{ item_id: "i1", product_id: "01KB2X9R4M7P3Q5S8T2V6W0YZA", product_name: "Bình", price_vnd: 1000, quantity: 1, line_value_vnd: 1000 }],
  order_value_vnd: 1000,
  created_at,
  is_trial: false,
  has_requests,
  active_requests: [],
});
const req = (order_code: string, status: RequestStatus, label: RequestLabel | null, created_at: string) => ({ order_code, status, label, created_at });

describe("requestRisk", () => {
  it("follows the inbox order of api.md §5", () => {
    const rows: [RequestStatus, RequestLabel | null][] = [
      ["needs_human", null],
      ["ready", "suspected_fake"],
      ["ready", "need_more_evidence"],
      ["ready", "not_photo_verified"],
      ["ready", "trusted"],
      ["assessing", null],
      ["awaiting_extra", null],
      ["capturing", null],
      ["capture_expired", null],
      ["reopened", null],
    ];
    const ranks = rows.map(([status, label]) => requestRisk({ status, label }));
    expect(ranks).toEqual([...ranks].sort((a, b) => a - b));
    expect(new Set(ranks).size).toBe(rows.length);
  });
});

describe("ordersByRisk", () => {
  it("keeps only orders with has_requests", () => {
    const out = ordersByRisk([order("A"), order("B", false)], [], false);
    expect(out.map((o) => o.order_code)).toEqual(["A"]);
  });

  it("puts the order with the riskier request first, whatever the order of the requests", () => {
    const out = ordersByRisk(
      [order("A"), order("B"), order("C")],
      [req("A", "ready", "trusted", "2026-11-30T10:00:00.000Z"), req("B", "ready", "suspected_fake", "2026-11-30T09:00:00.000Z"), req("C", "ready", "need_more_evidence", "2026-11-30T11:00:00.000Z")],
      false,
    );
    expect(out.map((o) => o.order_code)).toEqual(["B", "C", "A"]);
  });

  it("an order ranks by its riskiest request; equal risk puts the newer request first", () => {
    const out = ordersByRisk(
      [order("A"), order("B")],
      [
        req("A", "ready", "trusted", "2026-11-30T10:00:00.000Z"),
        req("A", "ready", "suspected_fake", "2026-11-29T10:00:00.000Z"),
        req("B", "ready", "suspected_fake", "2026-11-30T09:00:00.000Z"),
      ],
      false,
    );
    expect(out.map((o) => o.order_code)).toEqual(["A", "B"]);
  });

  it("with a filter on, orders with no matching request drop; without one, they come last (newest order first)", () => {
    const orders = [order("OLD", true, "2026-11-01T08:00:00.000Z"), order("NEW", true, "2026-11-20T08:00:00.000Z"), order("HIT")];
    const requests = [req("HIT", "ready", "trusted", "2026-11-30T10:00:00.000Z")];
    expect(ordersByRisk(orders, requests, true).map((o) => o.order_code)).toEqual(["HIT"]);
    expect(ordersByRisk(orders, requests, false).map((o) => o.order_code)).toEqual(["HIT", "NEW", "OLD"]);
  });
});
