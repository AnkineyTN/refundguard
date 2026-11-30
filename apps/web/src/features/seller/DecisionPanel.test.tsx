import type { RequestDetail } from "@refundguard/contracts/types";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { DecisionPanel } from "./DecisionPanel";
import detailExample from "../../../../../contracts/examples/valid/request_detail.trusted.json";
import notVerifiable from "../../../../../contracts/examples/valid/request_detail.not-verifiable.json";

const trusted = (detailExample as unknown as RequestDetail).items[0]!;
const groupC = (notVerifiable as unknown as RequestDetail).items[0]!;

describe("DecisionPanel", () => {
  it("decision disabled until verdict or needs_human", () => {
    render(<DecisionPanel item={{ ...trusted, verdict: null }} status="assessing" onDecide={vi.fn()} pending={false} error={null} />);
    expect(screen.queryByRole("button", { name: "Hoàn tiền" })).not.toBeInTheDocument();
    expect(screen.getByText(/Đang thẩm định/)).toBeInTheDocument();
  });

  it("records a decision for this item with a note", async () => {
    const onDecide = vi.fn();
    render(<DecisionPanel item={trusted} status="ready" onDecide={onDecide} pending={false} error={null} />);
    await userEvent.click(screen.getByRole("button", { name: "Từ chối" }));
    await userEvent.type(screen.getByLabelText("Ghi chú nội bộ"), "Khách không trả hàng");
    await userEvent.click(screen.getByRole("button", { name: "Xác nhận: Từ chối" }));
    expect(onDecide).toHaveBeenCalledWith({ item_id: trusted.item_id, decision: "reject", note: "Khách không trả hàng" });
  });

  it("shows the 3 reply drafts, each one copyable", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    render(<DecisionPanel item={trusted} status="ready" onDecide={vi.fn()} pending={false} error={null} />);
    const copies = screen.getAllByRole("button", { name: "Sao chép" });
    expect(copies).toHaveLength(3);
    await userEvent.click(copies[0]!);
    expect(writeText).toHaveBeenCalledWith(trusted.verdict!.reply_drafts.refund);
  });

  it("group (c) has no drafts but can still be decided", () => {
    render(<DecisionPanel item={groupC} status="ready" onDecide={vi.fn()} pending={false} error={null} />);
    expect(screen.queryByText("Tin nhắn soạn sẵn")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Hoàn tiền" })).toBeEnabled();
  });
});
