import type { RequestDetail } from "@refundguard/contracts/types";
import { describe, expect, it } from "vitest";
import withEmails from "../../../../../contracts/examples/valid/request_detail.with-emails.json";
import { cleanShopName, composeDecisionEmail, formatVnd } from "./decisionEmail";

const example = withEmails as unknown as RequestDetail;
const SHOP_URL = "https://d1abcd2efgh3ij.cloudfront.net/s/k7m4q2xa";

describe("composeDecisionEmail (mock copy of the API template)", () => {
  it("writes exactly the two emails of the contract example", () => {
    const [first, second] = example.emails!;
    expect(
      composeDecisionEmail("Gốm Lan Bát Tràng", SHOP_URL, [{ product_name: "Cốc sứ trắng", quantity: 3, line_value_vnd: 360_000, decision: "refund" }], false),
    ).toEqual([first!.subject, first!.body_text]);
    expect(
      composeDecisionEmail(
        "Gốm Lan Bát Tràng",
        SHOP_URL,
        [
          { product_name: "Bình gốm men lam", quantity: 1, line_value_vnd: 950_000, decision: "refund" },
          { product_name: "Đĩa gốm men lam", quantity: 2, line_value_vnd: 180_000, decision: "request_more_evidence" },
        ],
        false,
      ),
    ).toEqual([second!.subject, second!.body_text]);
  });

  it("says 'đã cập nhật quyết định' when a line already had a decision, and has no refund total without a refund", () => {
    const [subject, body] = composeDecisionEmail("Gốm Lan", SHOP_URL, [{ product_name: "Cốc", quantity: 1, line_value_vnd: 120_000, decision: "reject" }], true);
    expect(subject).toBe("Gốm Lan đã cập nhật quyết định cho yêu cầu hoàn hàng của bạn");
    expect(body).toBe(
      "Chào bạn,\n\nCốc: shop chưa đủ căn cứ để hoàn tiền. Bạn có thể trả lời email này để trao đổi với shop.\n\nEmail này được gửi tự động theo quyết định của shop Gốm Lan.",
    );
  });

  it("never holds an order code or a buyer name: it is not given any", () => {
    const [subject, body] = composeDecisionEmail("Gốm Lan", SHOP_URL, [{ product_name: "Cốc", quantity: 2, line_value_vnd: 240_000, decision: "refund" }], false);
    expect(`${subject}\n${body}`).not.toMatch(/DH-|Chào [A-ZĐ]/);
  });

  it("keeps a shop name on one line and writes amounts the Vietnamese way", () => {
    expect(cleanShopName("Gốm\r\nBcc: x@y.z")).toBe("Gốm Bcc: x@y.z");
    expect(cleanShopName("  \u0007 ")).toBe("Shop");
    expect(formatVnd(950_000)).toBe("950.000 ₫");
    expect(formatVnd(1_250_000)).toBe("1.250.000 ₫");
    expect(formatVnd(500)).toBe("500 ₫");
  });
});
