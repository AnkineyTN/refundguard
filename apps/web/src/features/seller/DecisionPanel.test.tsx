import type { RequestDetail } from "@refundguard/contracts/types";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { DecisionPanel, type DecisionDraft } from "./DecisionPanel";
import detailExample from "../../../../../contracts/examples/valid/request_detail.trusted.json";
import notVerifiable from "../../../../../contracts/examples/valid/request_detail.not-verifiable.json";
import withEmails from "../../../../../contracts/examples/valid/request_detail.with-emails.json";

const trusted = (detailExample as unknown as RequestDetail).items[0]!;
const groupC = { ...(notVerifiable as unknown as RequestDetail).items[0]!, decision: null };

/** Holds the draft like the verdict page does, and reports every change. */
function Harness({ onChange }: { onChange: (d: DecisionDraft | null) => void }) {
  const [value, setValue] = useState<DecisionDraft | null>(null);
  return <DecisionPanel item={trusted} status="ready" value={value} onChange={(d) => (setValue(d), onChange(d))} />;
}

describe("DecisionPanel", () => {
  it("no decision buttons until verdict or needs_human", () => {
    render(<DecisionPanel item={{ ...trusted, verdict: null }} status="assessing" value={null} onChange={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Hoàn tiền" })).not.toBeInTheDocument();
    expect(screen.getByText(/Đang thẩm định/)).toBeInTheDocument();
  });

  it.each([
    ["reopened" as const, "Yêu cầu này đã được mở lại. Người mua sẽ gửi yêu cầu mới; bạn quyết định ở lần gửi mới."],
    ["capture_expired" as const, "Người mua không chụp xong trong 30 phút nên không có kết luận."],
  ])("%s: says why there is no decision, and has no decision buttons (F1b)", (status, line) => {
    render(<DecisionPanel item={{ ...trusted, verdict: null }} status={status} value={null} onChange={vi.fn()} />);
    expect(screen.getByText(line)).toBeInTheDocument();
    for (const name of ["Hoàn tiền", "Từ chối", "Yêu cầu thêm bằng chứng"]) {
      expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
    }
  });

  it("picks a decision and a note without sending anything; picking it again clears it", async () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    await userEvent.click(screen.getByRole("button", { name: "Từ chối" }));
    await userEvent.type(screen.getByLabelText("Ghi chú nội bộ"), "Khách không trả hàng");
    expect(onChange).toHaveBeenLastCalledWith({ decision: "reject", note: "Khách không trả hàng" });
    expect(screen.queryByRole("button", { name: /Xác nhận/ })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Từ chối" }));
    expect(onChange).toHaveBeenLastCalledWith(null);
  });

  it("has no canned replies to copy: the buyer gets an email built from the decisions", () => {
    render(<DecisionPanel item={trusted} status="ready" value={null} onChange={vi.fn()} />);
    expect(screen.queryByText("Tin nhắn soạn sẵn")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Sao chép" })).not.toBeInTheDocument();
    expect(screen.queryByText(trusted.verdict!.reply_drafts.refund)).not.toBeInTheDocument();
  });

  it("under the decision, shows the state of the newest email that holds the line; opening it shows the text", async () => {
    const failed = (withEmails as unknown as RequestDetail).emails![1]!;
    render(<DecisionPanel item={trusted} status="ready" value={null} onChange={vi.fn()} email={failed} />);
    const status = screen.getByTestId(`email-status-${trusted.item_id}`);
    expect(within(status).getByText(/^Chưa gửi được email/).textContent).toBe("Chưa gửi được email. Nội dung vẫn lưu ở đây.");
    await userEvent.click(screen.getByText(/^Chưa gửi được email/));
    expect(screen.getByTestId("email-body").textContent).toBe(failed.body_text);
  });

  it("a not_sent email reads as the test mode; an older server without emails shows no email line", () => {
    const notSent = { ...(withEmails as unknown as RequestDetail).emails![0]!, status: "not_sent" as const, error_vi: "Chế độ thử: email không được gửi.", sent_at: null };
    const { rerender } = render(<DecisionPanel item={trusted} status="ready" value={null} onChange={vi.fn()} email={notSent} />);
    expect(screen.getByTestId(`email-status-${trusted.item_id}`).querySelector("summary")).toHaveTextContent(/^Chế độ thử: email không được gửi\.$/);
    rerender(<DecisionPanel item={trusted} status="ready" value={null} onChange={vi.fn()} />);
    expect(screen.queryByTestId(`email-status-${trusted.item_id}`)).not.toBeInTheDocument();
  });

  it.each(["ready", "needs_human", "awaiting_extra"] as const)("%s: an item that has a decision shows it and has no buttons and no note (F5)", (status) => {
    const decided = { ...trusted, decision: { decision: "refund" as const, note: "Ghi chú cũ", decided_at: "2026-12-03T01:00:00Z" } };
    const failed = (withEmails as unknown as RequestDetail).emails![1]!;
    render(<DecisionPanel item={decided} status={status} value={{ decision: "reject", note: "Nháp" }} onChange={vi.fn()} email={failed} />);
    expect(screen.getByTestId("decided")).toHaveTextContent(/^Đã quyết định: Hoàn tiền lúc /);
    for (const name of ["Hoàn tiền", "Từ chối", "Yêu cầu thêm bằng chứng"]) {
      expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
    }
    expect(screen.queryByLabelText("Ghi chú nội bộ")).not.toBeInTheDocument();
    expect(screen.queryByTestId("extra-cancel-note")).not.toBeInTheDocument();
    expect(screen.getByTestId(`email-status-${trusted.item_id}`)).toBeInTheDocument();
    expect(screen.queryByTestId("reopened-note")).not.toBeInTheDocument();
  });

  it("an item decided request_more_evidence says the buyer could send it again (F5)", () => {
    const decided = { ...trusted, decision: { decision: "request_more_evidence" as const, note: null, decided_at: "2026-12-03T01:00:00Z" } };
    render(<DecisionPanel item={decided} status="ready" value={null} onChange={vi.fn()} />);
    expect(screen.getByTestId("reopened-note")).toHaveTextContent("Người mua đã gửi lại được sản phẩm này.");
    expect(screen.queryByRole("button", { name: "Hoàn tiền" })).not.toBeInTheDocument();
  });

  it("group (c) can still be decided", () => {
    render(<DecisionPanel item={groupC} status="ready" value={null} onChange={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Hoàn tiền" })).toBeEnabled();
  });
});
