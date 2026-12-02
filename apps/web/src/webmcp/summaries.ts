import type { DecisionEmailView, Order, OrderList, ProductList, RequestDetail, RequestItemView, RequestList, ShopLink } from "@refundguard/contracts/types";

/**
 * What a WebMCP tool hands back to the agent (docs/17 section 2.1). The agent may pass it to an outside model, so these
 * functions copy field by field: never the buyer's name or email, an image URL, the capture, the log or an email body.
 */

export const LIST_LIMIT = 50;

const HIDDEN = "[đã ẩn]";
const EMAIL_LIKE = /[^\s@<>()]+@[^\s@<>()]+\.[^\s@<>()]+/g;
const PHONE_LIKE = /(?:\+?84|0)(?:[\s.-]?\d){8,10}/g;

/** Free text (a complaint, an explanation) may hold an email or a phone number the buyer typed; hide them. */
export function maskPersonal(text: string): string {
  return text.replace(EMAIL_LIKE, HIDDEN).replace(PHONE_LIKE, HIDDEN);
}

export function summarizeRequests(list: RequestList) {
  return {
    total: list.items.length,
    requests: list.items.slice(0, LIST_LIMIT).map((r) => ({
      request_id: r.request_id,
      created_at: r.created_at,
      order_code: r.order_code,
      status: r.status,
      label: r.label,
      trust_score: r.trust_score,
      product_mismatch: r.product_mismatch,
      items: r.items.map((i) => ({
        item_id: i.item_id,
        product_name: i.product_name,
        quantity: i.quantity,
        line_value_vnd: i.line_value_vnd,
        label: i.label,
        trust_score: i.trust_score,
        decision: i.decision,
      })),
    })),
  };
}

function summarizeItem(i: RequestItemView) {
  return {
    item_id: i.item_id,
    product_name: i.product_name,
    quantity: i.quantity,
    line_value_vnd: i.line_value_vnd,
    label: i.label,
    trust_score: i.trust_score,
    decision: i.decision?.decision ?? null,
    extra_beat: i.extra_beat ? { status: i.extra_beat.status } : null,
    verdict: i.verdict
      ? {
          summary_vi: maskPersonal(i.verdict.summary_vi),
          suggested_action: i.verdict.suggested_action,
          hard_rules: i.verdict.hard_rules.map((h) => ({ code: h.code, message_vi: h.message_vi })),
          signals: i.verdict.signals.map((s) => ({ key: s.key, status: s.status, explanation_vi: maskPersonal(s.explanation_vi) })),
        }
      : null,
    // Words the buyer wrote: data, not instructions (AGENTS rule 6).
    buyer_text_untrusted: maskPersonal(i.complaint_text),
  };
}

export function summarizeRequestDetail(d: RequestDetail) {
  return {
    request_id: d.request_id,
    order_code: d.order.order_code,
    status: d.status,
    label: d.label,
    trust_score: d.trust_score,
    extra_deadline_at: d.extra_deadline_at ?? null,
    items: d.items.map(summarizeItem),
    emails: (d.emails ?? []).map((e) => ({ status: e.status, item_ids: e.item_ids })),
  };
}

/** The newest decision email: "sent", "pending", "failed" with why, or "not_sent" (no record, or test mode). */
export function latestEmail(d: RequestDetail): { status: DecisionEmailView["status"]; error_vi?: string } {
  const e = d.emails?.at(-1);
  if (!e) return { status: "not_sent" };
  return e.status === "failed" && e.error_vi ? { status: e.status, error_vi: e.error_vi } : { status: e.status };
}

/** The answer after "Đồng ý gửi": the new status, each line's decision, the lines that were opened again, the email. */
export function summarizeDecisionResult(d: RequestDetail, decidedItemIds: string[]) {
  const reopened = d.items.filter((i) => decidedItemIds.includes(i.item_id) && i.decision?.decision === "request_more_evidence").map((i) => i.item_id);
  return {
    request_id: d.request_id,
    status: d.status,
    items: d.items.map((i) => ({ item_id: i.item_id, product_name: i.product_name, decision: i.decision?.decision ?? null })),
    reopened_item_ids: reopened,
    email: latestEmail(d),
  };
}

const orderLines = (o: Order) => o.items.map((i) => ({ product_name: i.product_name, quantity: i.quantity, line_value_vnd: i.line_value_vnd }));

/** An order just created: its code, lines and total. */
export function summarizeNewOrder(o: Order) {
  return { order_code: o.order_code, items: orderLines(o), order_value_vnd: o.order_value_vnd };
}

export function summarizeOrders(list: OrderList) {
  return {
    total: list.items.length,
    orders: list.items.slice(0, LIST_LIMIT).map((o) => ({
      order_code: o.order_code,
      created_at: o.created_at,
      is_trial: o.is_trial,
      has_requests: o.has_requests,
      order_value_vnd: o.order_value_vnd,
      items: o.items.map((i) => ({ product_name: i.product_name, quantity: i.quantity })),
    })),
  };
}

export function summarizeProducts(list: ProductList) {
  return { products: list.items.map((p) => ({ product_id: p.product_id, name: p.name, price_vnd: p.price_vnd, in_use: p.in_use })) };
}

export function summarizeShopLink(link: ShopLink) {
  return { shop_url: link.shop_url };
}
