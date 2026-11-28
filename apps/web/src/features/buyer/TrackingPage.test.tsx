import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import type { S } from "@/api/client";
import { BuyerRequestCard } from "./TrackingPage";

function renderCard(data: S<"BuyerRequest">) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <BuyerRequestCard data={data} justCreated={false} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const base: S<"BuyerRequest"> = {
  requestCode: "HS-7K2Q9M",
  status: "awaiting_review",
  buyerStatus: "under_review",
  product: { sku: "MUG-01", name: "Cốc sứ trắng 350ml" },
  reason: "damaged",
  challengesUsed: 1,
  challengesMax: 3,
  activeChallengeId: null,
  lastChallengeStatus: "completed",
  sellerMessage: null,
  decision: null,
};

describe("W-15 BuyerRequestCard", () => {
  it("never renders score or label, even if the payload carried them", () => {
    const leaky = { ...base, score: 86, label: "accept", signals: [{ key: "step_compliance" }] } as unknown as S<"BuyerRequest">;
    const { container } = renderCard(leaky);
    expect(screen.getByTestId("buyer-status")).toHaveTextContent("Đã gửi, shop đang xem xét");
    expect(container.textContent).not.toMatch(/86|Gợi ý|accept|điểm/i);
  });

  it("reshoot shows the seller message and a start button; expired shows attempts left", () => {
    renderCard({ ...base, status: "reshoot_requested", buyerStatus: "reshoot_requested", sellerMessage: "Ảnh hơi mờ." });
    expect(screen.getByText(/Ảnh hơi mờ/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Bắt đầu chụp" })).toHaveAttribute("href", "/r/HS-7K2Q9M/capture");
  });

  it("expired challenge copy uses remaining attempts", () => {
    renderCard({ ...base, status: "capturing", buyerStatus: "in_progress", lastChallengeStatus: "expired" });
    expect(screen.getByText("Phiên chụp đã hết hạn, còn 2 lượt.")).toBeInTheDocument();
  });
});
