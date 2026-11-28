import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { S } from "@/api/client";
import { DecisionPanel } from "./DecisionPanel";

const detail = (canReshoot: boolean): S<"SellerRequestDetail"> => ({
  id: "r1",
  code: "HS-7K2Q9M",
  createdAt: "2026-11-29T08:00:00.000Z",
  status: "awaiting_review",
  buyerEmail: "a@gmail.com",
  orderCode: "DEMO-001",
  buyerInputVerified: false,
  product: { sku: "MUG-01", name: "Cốc", description: "", referenceImages: [], referenceSource: "pre_upload" },
  reason: "damaged",
  description: "",
  challenges: [],
  verdict: null,
  batchAlert: null,
  canReshoot,
});

const renderPanel = (d: S<"SellerRequestDetail">) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <DecisionPanel detail={d} />
    </QueryClientProvider>,
  );

describe("DecisionPanel", () => {
  it("reshoot hidden when canReshoot false", () => {
    renderPanel(detail(false));
    expect(screen.queryByRole("button", { name: "Yêu cầu chụp lại" })).toBeNull();
    expect(screen.getByRole("button", { name: "Chấp nhận" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Từ chối" })).toBeInTheDocument();
  });

  it("reshoot shown when canReshoot true", () => {
    renderPanel(detail(true));
    expect(screen.getByRole("button", { name: "Yêu cầu chụp lại" })).toBeInTheDocument();
  });
});
