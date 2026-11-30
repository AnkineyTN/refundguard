import type { RequestDetail } from "@refundguard/contracts/types";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { VerdictSummary } from "./VerdictSummary";
import trusted from "../../../../../contracts/examples/valid/request_detail.trusted.json";
import notVerifiable from "../../../../../contracts/examples/valid/request_detail.not-verifiable.json";

const first = (d: unknown) => (d as RequestDetail).items[0]!;

describe("VerdictSummary", () => {
  it("shows label, score, 6 signals and the suggested action of one item", () => {
    const item = first(trusted);
    render(<VerdictSummary item={item} />);
    expect(screen.getByTestId("label-badge")).toHaveTextContent(`Đáng tin · ${item.trust_score}`);
    expect(screen.getAllByTestId(/^signal-/)).toHaveLength(6);
    expect(screen.getByText("Đề xuất: hoàn tiền")).toBeInTheDocument();
  });

  it("not_photo_verified shows no score", () => {
    render(<VerdictSummary item={first(notVerifiable)} />);
    expect(screen.getByTestId("label-badge")).toHaveTextContent(/^Chưa xác thực bằng ảnh$/);
    expect(screen.queryAllByTestId(/^signal-/)).toHaveLength(0);
  });
});
