import { afterEach, describe, expect, it, vi } from "vitest";
import { composeDecisionEmail, decisionEmailSentByServer } from "./decisionEmail";

const base = { shopName: "Gốm Lan", shopUrl: "https://thatkhong.example/s/k7m4q2xa", buyerName: "Minh", orderCode: "DH-7K2Q9M" };

describe("composeDecisionEmail", () => {
  it("one line per product with its quantity, then the refund total of the refunded lines", () => {
    const { subject, body } = composeDecisionEmail({
      ...base,
      lines: [
        { product_name: "Cốc gốm", quantity: 2, line_value_vnd: 240_000, decision: "refund" },
        { product_name: "Đĩa gốm", quantity: 1, line_value_vnd: 90_000, decision: "refund" },
        { product_name: "Áo thun", quantity: 1, line_value_vnd: 189_000, decision: "reject" },
      ],
    });
    expect(subject).toBe("Kết quả yêu cầu hoàn hàng đơn DH-7K2Q9M");
    expect(body.split("\n")).toEqual([
      "Chào Minh,",
      "",
      "Gốm Lan đã xem yêu cầu hoàn hàng của bạn cho đơn DH-7K2Q9M. Kết quả cho từng sản phẩm:",
      "",
      "- Cốc gốm (số lượng 2): Đồng ý hoàn tiền 240.000 ₫.",
      "- Đĩa gốm (số lượng 1): Đồng ý hoàn tiền 90.000 ₫.",
      "- Áo thun (số lượng 1): Chưa đủ căn cứ để hoàn tiền cho sản phẩm này.",
      "",
      "Tổng giá trị hoàn: 330.000 ₫.",
      "",
      "Bạn liên hệ shop nếu cần trao đổi thêm.",
      "",
      "Trân trọng,",
      "Gốm Lan",
    ]);
  });

  it("has no refund total when nothing is refunded", () => {
    const { body } = composeDecisionEmail({
      ...base,
      lines: [{ product_name: "Cốc gốm", quantity: 1, line_value_vnd: 120_000, decision: "request_more_evidence" }],
    });
    expect(body).toContain(
      "- Cốc gốm (số lượng 1): Shop cần thêm ảnh. Bạn mở lại link của shop, nhập lại mã đơn và gửi yêu cầu mới cho sản phẩm này giúp shop nhé. Link: https://thatkhong.example/s/k7m4q2xa",
    );
    expect(body).not.toContain("Tổng giá trị hoàn");
  });
});

describe("decisionEmailSentByServer", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("is true while the seller API is mocked, false against the real API (it does not send emails yet)", () => {
    vi.stubEnv("VITE_API_REAL", "");
    expect(decisionEmailSentByServer()).toBe(true);
    vi.stubEnv("VITE_API_REAL", "buyer,seller");
    expect(decisionEmailSentByServer()).toBe(false);
  });
});
