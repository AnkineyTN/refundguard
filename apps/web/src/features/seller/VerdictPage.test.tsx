import type { DecisionRequest } from "@refundguard/contracts/types";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { sellerHandlers } from "@/mocks/handlers/seller";
import { clearJar, setSellerCookie } from "@/mocks/jar";
import { getState, resetStore, transact, updateSettings } from "@/mocks/store";
import { createRequest } from "@/mocks/store/request";
import { settle } from "@/mocks/store/verdict";
import { renderRoutes } from "@/test/render";
import VerdictPage from "./VerdictPage";

const server = setupServer(...sellerHandlers);
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
beforeEach(() => {
  resetStore();
  clearJar();
  updateSettings({ latency: "fast", scenario: "all_pass" });
  setSellerCookie({ shop_id: "k7m4q2xa" });
});
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

/** The user's case: line 1 "bị vỡ" (group a), line 2 "thiếu hàng" (group c), already assessed. */
function brokenAndMissing(): string {
  return transact((s, c) => {
    const { requestId } = createRequest(s, c, "k7m4q2xa", {
      order_code: "DH-7K2Q9M",
      buyer_name: "Minh",
      buyer_email: "minh@example.com",
      consent: true,
      items: [
        { item_id: "i1", complaint_text: "Bình bị vỡ ở miệng." },
        { item_id: "i2", complaint_text: "Shop giao thiếu hàng." },
      ],
    });
    const r = s.requests[requestId]!;
    r.status = "assessing";
    r.assess_ready_at = c.now;
    settle(s, c);
    return requestId;
  });
}

describe("VerdictPage", () => {
  it("lists every item, marks the group (c) one as no photo, and sends both decisions in one call", async () => {
    const id = brokenAndMissing();
    const calls: DecisionRequest[] = [];
    server.events.on("request:start", async ({ request }) => {
      if (request.url.endsWith("/decision")) calls.push((await request.clone().json()) as DecisionRequest);
    });
    renderRoutes([{ path: "/seller/requests/:id", element: <VerdictPage /> }], `/seller/requests/${id}`);

    const summary = await screen.findByTestId("item-summary");
    expect(within(summary).getAllByRole("listitem")).toHaveLength(2);
    expect(within(summary).getByText("Không cần chụp")).toBeInTheDocument();
    const card1 = screen.getByTestId("item-card-i1");
    const card2 = screen.getByTestId("item-card-i2");
    expect(within(card2).getByText("Không cần chụp")).toBeInTheDocument();
    expect(within(card2).getByText(/Shop giao thiếu hàng/)).toBeInTheDocument();

    await userEvent.click(within(card1).getByRole("button", { name: "Hoàn tiền" }));
    await userEvent.click(within(card2).getByRole("button", { name: "Từ chối" }));
    await userEvent.click(screen.getByRole("button", { name: "Gửi quyết định cho 2 món" }));

    await waitFor(() => expect(within(card2).getByTestId("decided")).toHaveTextContent("Từ chối"));
    expect(within(card1).getByTestId("decided")).toHaveTextContent("Hoàn tiền");
    expect(calls).toEqual([
      {
        items: [
          { item_id: "i1", decision: "refund", note: null },
          { item_id: "i2", decision: "reject", note: null },
        ],
      },
    ]);
    expect(screen.queryByTestId("decision-bar")).not.toBeInTheDocument();
    expect(getState().requests[id]!.items.map((i) => i.decision?.decision)).toEqual(["refund", "reject"]);
  });

  it("names a line 'Tên x số lượng' and shows the value that would be refunded for the whole line", async () => {
    const id = transact((s, c) => {
      const { requestId } = createRequest(s, c, "k7m4q2xa", {
        order_code: "DH-CUP2X2",
        buyer_name: "Minh",
        buyer_email: "minh@example.com",
        consent: true,
        items: [{ item_id: "i1", complaint_text: "Cốc bị nứt ở quai." }],
      });
      const r = s.requests[requestId]!;
      r.status = "assessing";
      r.assess_ready_at = c.now;
      settle(s, c);
      return requestId;
    });
    renderRoutes([{ path: "/seller/requests/:id", element: <VerdictPage /> }], `/seller/requests/${id}`);
    const summary = await screen.findByTestId("item-summary");
    expect(within(summary).getByText("Cốc gốm men lam x2")).toBeInTheDocument();
    expect(within(summary).getByText("240.000 ₫")).toBeInTheDocument();
    const card = screen.getByTestId("item-card-i1");
    expect(within(card).getByRole("heading", { name: /Cốc gốm men lam x2/ })).toBeInTheDocument();
    expect(within(card).getByTestId("refund-value")).toHaveTextContent("Giá trị hoàn: 240.000 ₫ (120.000 ₫ x 2)");
    expect(screen.getByRole("link", { name: "← Hộp yêu cầu" })).toHaveAttribute("href", "/seller/requests?order=DH-CUP2X2");
  });
});
