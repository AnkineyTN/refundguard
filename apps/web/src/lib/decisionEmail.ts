import type { SellerDecision } from "@refundguard/contracts/types";
import { mockedGroups } from "@/api/mode";
import { formatVnd } from "./items";

/** One decided line of a request, as the buyer reads it in the email. */
export interface DecisionEmailLine {
  product_name: string;
  quantity: number;
  line_value_vnd: number;
  decision: SellerDecision;
}

export interface DecisionEmailInput {
  shopName: string;
  /** The shop's fixed link: the buyer sends a new request there for a product that needs more evidence. */
  shopUrl: string | null;
  buyerName: string;
  orderCode: string;
  lines: readonly DecisionEmailLine[];
}

export interface DecisionEmail {
  subject: string;
  body: string;
}

/**
 * What each decision tells the buyer. Fixed sentences written by code (no model text), and never the seller's internal
 * note, the score, the label or the signals: the buyer only learns the outcome.
 */
const LINE_VI: Record<SellerDecision, (l: DecisionEmailLine, shopUrl: string | null) => string> = {
  refund: (l) => `Đồng ý hoàn tiền ${formatVnd(l.line_value_vnd)}.`,
  reject: () => "Chưa đủ căn cứ để hoàn tiền cho sản phẩm này.",
  // The line is opened again (docs/14-ui-more-evidence.md, C2h): the buyer sends a new request for it and shoots again.
  request_more_evidence: (_, shopUrl) =>
    `Shop cần thêm ảnh. Bạn mở lại link của shop, nhập lại mã đơn và gửi yêu cầu mới cho sản phẩm này giúp shop nhé.${shopUrl ? ` Link: ${shopUrl}` : ""}`,
};

/** The email the buyer gets after the seller sends decisions: one line per decided product, then the refund total. */
export function composeDecisionEmail({ shopName, shopUrl, buyerName, orderCode, lines }: DecisionEmailInput): DecisionEmail {
  const refund = lines.filter((l) => l.decision === "refund").reduce((sum, l) => sum + l.line_value_vnd, 0);
  const body = [
    `Chào ${buyerName},`,
    "",
    `${shopName} đã xem yêu cầu hoàn hàng của bạn cho đơn ${orderCode}. Kết quả cho từng sản phẩm:`,
    "",
    ...lines.map((l) => `- ${l.product_name} (số lượng ${l.quantity}): ${LINE_VI[l.decision](l, shopUrl)}`),
    ...(refund > 0 ? ["", `Tổng giá trị hoàn: ${formatVnd(refund)}.`] : []),
    "",
    "Bạn liên hệ shop nếu cần trao đổi thêm.",
    "",
    "Trân trọng,",
    shopName,
  ].join("\n");
  return { subject: `Kết quả yêu cầu hoàn hàng đơn ${orderCode}`, body };
}

/**
 * Whether sending decisions also emails the buyer. Only the mock does it for now; the API still needs the change
 * (proposal in docs/15-decision-email.md). Against the real API the seller copies the email instead.
 */
export function decisionEmailSentByServer(): boolean {
  return mockedGroups().includes("seller");
}
