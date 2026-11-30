import type { RequestDetail } from "@refundguard/contracts/types";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { DecisionPanel, type DecisionDraft } from "./DecisionPanel";
import detailExample from "../../../../../contracts/examples/valid/request_detail.trusted.json";
import notVerifiable from "../../../../../contracts/examples/valid/request_detail.not-verifiable.json";

const trusted = (detailExample as unknown as RequestDetail).items[0]!;
const groupC = (notVerifiable as unknown as RequestDetail).items[0]!;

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

  it("shows the 3 reply drafts, each one copyable", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    render(<DecisionPanel item={trusted} status="ready" value={null} onChange={vi.fn()} />);
    const copies = screen.getAllByRole("button", { name: "Sao chép" });
    expect(copies).toHaveLength(3);
    await userEvent.click(copies[0]!);
    expect(writeText).toHaveBeenCalledWith(trusted.verdict!.reply_drafts.refund);
  });

  it("group (c) has no drafts but can still be decided", () => {
    render(<DecisionPanel item={groupC} status="ready" value={null} onChange={vi.fn()} />);
    expect(screen.queryByText("Tin nhắn soạn sẵn")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Hoàn tiền" })).toBeEnabled();
  });
});
