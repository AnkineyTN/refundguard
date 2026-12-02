import type { DecisionEmailStatus, SellerDecision } from "@refundguard/contracts/types";

/**
 * Mock copy of services/api/app/decision_email.py `compose` (docs/contracts/api.md "Email quyết định cho người mua").
 * The text holds product names, quantities, refund values and the shop link, never the order code, a phone number,
 * the buyer's name, the seller's note, a label or a score. The web app never writes emails: it shows these records.
 */

export interface DecidedLine {
  product_name: string;
  quantity: number;
  line_value_vnd: number;
  decision: SellerDecision;
}

const MAX_SUBJECT_LENGTH = 200;
const MAX_BODY_LENGTH = 4000;

/** `45000` → `45.000 ₫`, as the server writes it. */
export function formatVnd(amount: number): string {
  return `${String(amount).replace(/\B(?=(\d{3})+(?!\d))/g, ".")} ₫`;
}

/** The shop name on one line, without control characters; empty becomes "Shop". */
export function cleanShopName(name: string): string {
  return name.replace(/\s/g, " ").replace(/\p{C}/gu, "").split(" ").filter(Boolean).join(" ") || "Shop";
}

/** `[subject, body_text]` of one decision round; `updated` when one of its lines already had a decision. */
export function composeDecisionEmail(shopName: string, shopUrl: string, lines: readonly DecidedLine[], updated: boolean): [string, string] {
  const name = cleanShopName(shopName);
  const subject = updated ? `${name} đã cập nhật quyết định cho yêu cầu hoàn hàng của bạn` : `${name} đã xử lý yêu cầu hoàn hàng của bạn`;
  const paragraphs = ["Chào bạn,"];
  let refunded = 0;
  for (const l of lines) {
    const product = l.product_name.split(/\s+/).filter(Boolean).join(" ");
    if (l.decision === "refund") {
      refunded += l.line_value_vnd;
      paragraphs.push(`${product} (số lượng ${l.quantity}): shop đồng ý hoàn tiền ${formatVnd(l.line_value_vnd)}.`);
    } else if (l.decision === "reject") {
      paragraphs.push(`${product}: shop chưa đủ căn cứ để hoàn tiền. Bạn có thể trả lời email này để trao đổi với shop.`);
    } else {
      paragraphs.push(`${product}: shop cần thêm ảnh. Bạn mở ${shopUrl}, nhập lại mã đơn của bạn và chụp lại sản phẩm này.`);
    }
  }
  if (lines.some((l) => l.decision === "refund")) paragraphs.push(`Tổng tiền hoàn: ${formatVnd(refunded)}.`);
  paragraphs.push(`Email này được gửi tự động theo quyết định của shop ${name}.`);
  return [subject.slice(0, MAX_SUBJECT_LENGTH), paragraphs.join("\n\n").slice(0, MAX_BODY_LENGTH)];
}

/** What the dev panel makes the next decision email do. */
export type EmailOutcome = Exclude<DecisionEmailStatus, "pending">;

/** error_vi of a record (api.md, table under "RequestDetail.emails"). */
export const EMAIL_ERROR_VI: Record<EmailOutcome, string | null> = {
  sent: null,
  failed: "Chưa gửi được email. Nội dung vẫn lưu ở đây.",
  not_sent: "Chế độ thử: email không được gửi.",
};
