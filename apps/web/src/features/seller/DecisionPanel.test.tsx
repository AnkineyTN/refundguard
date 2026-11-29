import type { RequestDetail } from "@refundguard/contracts/types";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { DecisionPanel } from "./DecisionPanel";
import detailExample from "../../../../../contracts/examples/valid/request_detail.trusted.json";
import notVerifiable from "../../../../../contracts/examples/valid/request_detail.not-verifiable.json";

const trusted = detailExample as unknown as RequestDetail;

describe("DecisionPanel", () => {
  it("decision disabled until verdict or needs_human", () => {
    render(<DecisionPanel detail={{ ...trusted, status: "assessing", verdict: null }} onDecide={vi.fn()} pending={false} error={null} />);
    expect(screen.queryByRole("button", { name: "Hoàn tiền" })).not.toBeInTheDocument();
    expect(screen.getByText(/Đang thẩm định/)).toBeInTheDocument();
  });

  it("records a decision with a note; reply draft follows the chosen action", async () => {
    const onDecide = vi.fn();
    render(<DecisionPanel detail={trusted} onDecide={onDecide} pending={false} error={null} />);
    await userEvent.click(screen.getByRole("button", { name: "Từ chối" }));
    expect(screen.getByLabelText("Tin nhắn soạn sẵn")).toHaveValue(trusted.verdict!.reply_drafts.reject);
    await userEvent.type(screen.getByLabelText("Ghi chú nội bộ"), "Khách không trả hàng");
    await userEvent.click(screen.getByRole("button", { name: "Xác nhận: Từ chối" }));
    expect(onDecide).toHaveBeenCalledWith({ decision: "reject", note: "Khách không trả hàng" });
  });

  it("copy reply draft", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    render(<DecisionPanel detail={trusted} onDecide={vi.fn()} pending={false} error={null} />);
    await userEvent.click(screen.getByRole("button", { name: "Hoàn tiền" }));
    await userEvent.click(screen.getByRole("button", { name: "Sao chép tin nhắn" }));
    expect(writeText).toHaveBeenCalledWith(trusted.verdict!.reply_drafts.refund);
  });

  it("group (c) has no drafts but can still be decided", () => {
    render(<DecisionPanel detail={notVerifiable as unknown as RequestDetail} onDecide={vi.fn()} pending={false} error={null} />);
    expect(screen.getByRole("button", { name: "Hoàn tiền" })).toBeEnabled();
  });
});
