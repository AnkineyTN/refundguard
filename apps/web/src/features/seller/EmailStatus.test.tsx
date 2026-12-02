import type { RequestDetail } from "@refundguard/contracts/types";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import withEmails from "../../../../../contracts/examples/valid/request_detail.with-emails.json";
import { EmailStatus, summaryOf } from "./EmailStatus";

const [single, shared] = (withEmails as unknown as RequestDetail).emails!;

describe("EmailStatus", () => {
  it("a shared email says so and marks only this product's paragraph", () => {
    render(<EmailStatus email={shared!} itemId="i2" productName="Đĩa gốm men lam" />);
    expect(screen.getByTestId("email-shared")).toHaveTextContent("(chung cho 2 sản phẩm)");
    const own = screen.getAllByTestId("email-own-paragraph");
    expect(own).toHaveLength(1);
    expect(own[0]).toHaveTextContent(/^Đĩa gốm men lam: shop cần thêm ảnh\./);
    // The whole text is still there, unchanged, for a seller who sends it by hand.
    expect(screen.getByTestId("email-body").textContent).toBe(shared!.body_text);
  });

  it("the other product of the same email gets its own paragraph marked", () => {
    render(<EmailStatus email={shared!} itemId="i1" productName="Bình gốm men lam" />);
    expect(screen.getByTestId("email-own-paragraph")).toHaveTextContent(/^Bình gốm men lam \(số lượng 1\): shop đồng ý hoàn tiền 950\.000 ₫\.$/);
  });

  it("an email for one product has no shared note and no marking", () => {
    render(<EmailStatus email={single!} itemId="i3" productName="Cốc sứ trắng" />);
    expect(screen.queryByTestId("email-shared")).not.toBeInTheDocument();
    expect(screen.queryByTestId("email-own-paragraph")).not.toBeInTheDocument();
    expect(screen.getByTestId("email-body").textContent).toBe(single!.body_text);
  });

  it("a product whose name starts another one's name only marks its own paragraph", () => {
    const email = { ...shared!, body_text: "Chào bạn,\n\nCốc sứ (số lượng 1): shop đồng ý hoàn tiền 10.000 ₫.\n\nCốc: shop chưa đủ căn cứ để hoàn tiền." };
    render(<EmailStatus email={email} itemId="i2" productName="Cốc" />);
    expect(screen.getAllByTestId("email-own-paragraph").map((p) => p.textContent)).toEqual(["Cốc: shop chưa đủ căn cứ để hoàn tiền."]);
  });

  it("a failed email says why once: the SMTP sentence already starts with 'Chưa gửi được email', the rate-limit one does not", () => {
    const failed = { ...single!, status: "failed" as const, sent_at: null };
    expect(summaryOf({ ...failed, error_vi: "Chưa gửi được email. Nội dung vẫn lưu ở đây." })).toBe("Chưa gửi được email. Nội dung vẫn lưu ở đây.");
    expect(summaryOf({ ...failed, error_vi: "Đã chạm giới hạn email hôm nay." })).toBe("Chưa gửi được email. Đã chạm giới hạn email hôm nay.");
    expect(summaryOf({ ...failed, error_vi: null })).toBe("Chưa gửi được email");
    expect(summaryOf({ ...failed, status: "not_sent", error_vi: "Chế độ thử: email không được gửi." })).toBe("Chế độ thử: email không được gửi.");
  });

  it("shows the failed sentence in the card without repeating it", () => {
    const failed = { ...single!, status: "failed" as const, sent_at: null, error_vi: "Chưa gửi được email. Nội dung vẫn lưu ở đây." };
    render(<EmailStatus email={failed} itemId="i3" productName="Cốc sứ trắng" />);
    expect(screen.getByTestId("email-status-i3").querySelector("summary")!.textContent).toBe("Chưa gửi được email. Nội dung vẫn lưu ở đây.");
  });
});
