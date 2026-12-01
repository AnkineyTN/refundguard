import type { Order, RequestLabel, RequestStatus, RequestSummary } from "@refundguard/contracts/types";

/** Label of a request from worst to best (docs/contracts/api.md §5, endpoint 13). */
const LABEL_RANK: Record<RequestLabel, number> = { suspected_fake: 1, need_more_evidence: 2, not_photo_verified: 3, trusted: 4 };

/** Status of a request that has no label yet, after the labelled ones. */
const STATUS_RANK: Partial<Record<RequestStatus, number>> = { assessing: 5, awaiting_extra: 6, capturing: 7, capture_expired: 8, reopened: 9 };

/**
 * Risk of one request, lower is riskier: needs_human, suspected_fake, need_more_evidence, not_photo_verified,
 * trusted, assessing, awaiting_extra, capturing, capture_expired, reopened (the order of the inbox, api.md §5).
 */
export function requestRisk(r: Pick<RequestSummary, "status" | "label">): number {
  if (r.status === "needs_human") return 0;
  if (r.label) return LABEL_RANK[r.label];
  return STATUS_RANK[r.status] ?? 10;
}

/**
 * The orders of the "Yêu cầu hoàn hàng" tab, riskiest first (docs/11-ui-changes.md §3.3). `requests` are the rows of
 * endpoint 13 for the active filter. Only orders with has_requests stay; with a filter on, only those with at least
 * one matching request. An order ranks by its riskiest request; equal risk puts the order with the newer request
 * first. Orders without a request in `requests` (the unfiltered list leaves out requests whose lines are all group
 * (c)) come last, newest order first.
 */
export function ordersByRisk(orders: readonly Order[], requests: readonly Pick<RequestSummary, "order_code" | "status" | "label" | "created_at">[], filtered: boolean): Order[] {
  const best = new Map<string, { risk: number; at: number }>();
  for (const r of requests) {
    const risk = requestRisk(r);
    const at = Date.parse(r.created_at);
    const cur = best.get(r.order_code);
    if (!cur) best.set(r.order_code, { risk, at });
    else best.set(r.order_code, { risk: Math.min(cur.risk, risk), at: Math.max(cur.at, at) });
  }
  const shown = orders.filter((o) => o.has_requests && (!filtered || best.has(o.order_code)));
  return shown.toSorted((a, b) => {
    const x = best.get(a.order_code);
    const y = best.get(b.order_code);
    if (x && y) return x.risk - y.risk || y.at - x.at || Date.parse(b.created_at) - Date.parse(a.created_at);
    if (x) return -1;
    if (y) return 1;
    return Date.parse(b.created_at) - Date.parse(a.created_at);
  });
}
