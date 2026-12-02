import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setupServer } from "msw/node";
import { useLocation } from "react-router";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { buyerHandlers } from "@/mocks/handlers/buyer";
import { clearJar } from "@/mocks/jar";
import { getState, resetStore, transact, updateSettings } from "@/mocks/store";
import { saveOrderDiscountMeta } from "@/lib/orderDiscounts";
import { renderRoutes } from "@/test/render";
import { claimedFrom, claimedLabels } from "./claimed";
import ShopPage from "./ShopPage";

function CaptureProbe() {
  return <p data-testid="claimed">{claimedLabels(claimedFrom(useLocation().state)).join(" | ")}</p>;
}

const server = setupServer(...buyerHandlers);
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
beforeEach(() => {
  resetStore();
  clearJar();
  updateSettings({ latency: "fast", scenario: "all_pass" });
});
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const routes = [
  { path: "/s/:shopId", element: <ShopPage /> },
  { path: "/capture", element: <CaptureProbe /> },
  { path: "/done", element: <p>done</p> },
];

async function lookup(code: string) {
  const r = renderRoutes(routes, "/s/k7m4q2xa");
  await userEvent.type(await screen.findByLabelText("Mã đơn hàng"), code);
  await userEvent.click(screen.getByRole("button", { name: "Xác nhận" }));
  return r;
}

describe("ShopPage", () => {
  it("picks two lines (one sold twice), one complaint each, and sends them in one request; the code never enters the URL", async () => {
    const { router } = await lookup(" dh-cup2x2 ");
    expect(await screen.findByText(/Đơn DH-CUP2X2 · 2 sản phẩm/)).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/s/k7m4q2xa");
    await userEvent.click(screen.getByRole("checkbox", { name: "Cốc gốm men lam" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Tai nghe không dây" }));
    const boxes = screen.getAllByLabelText("Sản phẩm này gặp vấn đề gì?");
    expect(boxes).toHaveLength(2);
    // One product is one order line (S1): the word "món" is never shown, the placeholder included.
    expect(document.body.textContent).not.toMatch(/món/i);
    expect(boxes[0]).toHaveAttribute("placeholder", "Mô tả lỗi: vỡ, rách, sai màu, sai cỡ, thiếu hàng…");
    await userEvent.type(boxes[0]!, "Cốc bị nứt ở quai.");
    await userEvent.type(boxes[1]!, "Tai nghe bị mẻ ở vỏ.");
    await userEvent.type(screen.getByLabelText("Họ tên"), "Trần Minh");
    await userEvent.type(screen.getByLabelText("Email"), "Minh@Example.com");
    const send = screen.getByRole("button", { name: "Gửi yêu cầu" });
    expect(send).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox", { name: /Tôi đồng ý/ }));
    await userEvent.click(send);
    await waitFor(() => expect(router.state.location.pathname).toBe("/capture"));
    expect(router.state.location.search).toBe("");
    const req = Object.values(getState().requests).find((r) => r.order_code === "DH-CUP2X2")!;
    expect(req.buyer.email).toBe("minh@example.com");
    expect(req.items.map((i) => [i.item_id, i.complaint_text])).toEqual([
      ["i1", "Cốc bị nứt ở quai."],
      ["i2", "Tai nghe bị mẻ ở vỏ."],
    ]);
  });

  it("a line with an open request is dimmed and cannot be picked; every item group (c) goes to /done", async () => {
    const { router } = await lookup("DH-TRIAL2");
    const claimed = await screen.findByRole("checkbox", { name: "Bình gốm men lam" });
    expect(claimed).toBeDisabled();
    expect(screen.getByText("Sản phẩm này đã gửi yêu cầu")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("checkbox", { name: "Tai nghe không dây" }));
    await userEvent.type(screen.getByLabelText("Sản phẩm này gặp vấn đề gì?"), "Shop giao thiếu tai nghe.");
    await userEvent.type(screen.getByLabelText("Họ tên"), "Trần Minh");
    await userEvent.type(screen.getByLabelText("Email"), "minh@example.com");
    await userEvent.click(screen.getByRole("checkbox", { name: /Tôi đồng ý/ }));
    await userEvent.click(screen.getByRole("button", { name: "Gửi yêu cầu" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/done"));
  });

  it("a wrong code shows the guide's message and keeps the input", async () => {
    await lookup("DH-NOPE00");
    expect(await screen.findByText(/Không tìm thấy mã đơn này/)).toBeInTheDocument();
    expect(screen.getByLabelText("Mã đơn hàng")).toHaveValue("DH-NOPE00");
  });

  it("one broken item and one missing item: both are sent, the capture screen gets both labels", async () => {
    const { router } = await lookup("DH-7K2Q9M");
    await userEvent.click(await screen.findByRole("checkbox", { name: "Bình gốm men lam" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Bộ 6 chén men rạn" }));
    const boxes = screen.getAllByLabelText("Sản phẩm này gặp vấn đề gì?");
    await userEvent.type(boxes[0]!, "Bình bị vỡ ở miệng.");
    await userEvent.type(boxes[1]!, "Shop giao thiếu hàng.");
    await userEvent.type(screen.getByLabelText("Họ tên"), "Trần Minh");
    await userEvent.type(screen.getByLabelText("Email"), "minh@example.com");
    await userEvent.click(screen.getByRole("checkbox", { name: /Tôi đồng ý/ }));
    await userEvent.click(screen.getByRole("button", { name: "Gửi yêu cầu" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/capture"));
    expect(screen.getByTestId("claimed")).toHaveTextContent("Bình gốm men lam x1 | Bộ 6 chén men rạn x1");
    const req = Object.values(getState().requests).find((r) => r.order_code === "DH-7K2Q9M")!;
    expect(req.items.map((i) => i.group)).toEqual(["physical_damage", "not_verifiable"]);
    expect(getState().sessions[req.request_id]!.beats).toHaveLength(3);
  });

  it("shows one row per product with its quantity; the one-photo note appears under a ticked product bought in quantity", async () => {
    await lookup("DH-CUP2X2");
    expect(await screen.findByText("Cốc gốm men lam")).toBeInTheDocument();
    expect(screen.getByText("Tai nghe không dây")).toBeInTheDocument();
    expect(screen.getAllByTestId("quantity-tag").map((t) => t.textContent)).toEqual(["SL: 2", "SL: 1"]);
    expect(screen.queryByText(/x2/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Bạn chỉ cần chụp 1 chiếc/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("checkbox", { name: "Cốc gốm men lam" }));
    expect(screen.getByTestId("quantity-note-i1")).toHaveTextContent(
      "Bạn chỉ cần chụp 1 chiếc bị lỗi. Nếu được chấp nhận, cả 2 chiếc Cốc gốm men lam sẽ được hoàn.",
    );
    await userEvent.click(screen.getByRole("checkbox", { name: "Tai nghe không dây" }));
    expect(screen.queryByTestId("quantity-note-i2")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("checkbox", { name: "Cốc gốm men lam" }));
    expect(screen.queryByTestId("quantity-note-i1")).not.toBeInTheDocument();
  });

  it("hands the capture screen the product and quantity of every line sent", async () => {
    const { router } = await lookup("DH-CUP2X2");
    await userEvent.click(await screen.findByRole("checkbox", { name: "Cốc gốm men lam" }));
    await userEvent.type(screen.getByLabelText("Sản phẩm này gặp vấn đề gì?"), "Cốc bị nứt ở quai.");
    await userEvent.type(screen.getByLabelText("Họ tên"), "Trần Minh");
    await userEvent.type(screen.getByLabelText("Email"), "minh@example.com");
    await userEvent.click(screen.getByRole("checkbox", { name: /Tôi đồng ý/ }));
    await userEvent.click(screen.getByRole("button", { name: "Gửi yêu cầu" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/capture"));
    expect(claimedFrom(router.state.location.state)).toEqual([{ product_name: "Cốc gốm men lam", quantity: 2 }]);
    expect(screen.getByTestId("claimed")).toHaveTextContent("Cốc gốm men lam x2");
  });

  it("fills the complaint textarea when a common preset is clicked", async () => {
    await lookup("DH-CUP2X2");
    await userEvent.click(await screen.findByRole("checkbox", { name: "Cốc gốm men lam" }));
    const preset = screen.getByRole("button", { name: "Sai màu sắc" });
    await userEvent.click(preset);
    expect(screen.getByLabelText("Sản phẩm này gặp vấn đề gì?")).toHaveValue("Sản phẩm giao sai màu so với mô tả.");
    expect(preset).toHaveAttribute("aria-pressed", "true");
  });

  it("shows only the refund value of each line and the refund total: no price, discount or order total", async () => {
    localStorage.clear();
    const order = getState().orders.find((o) => o.order_code === "DH-CUP2X2")!;
    const p1 = order.items[0]!;
    const p2 = order.items[1]!;
    saveOrderDiscountMeta("DH-CUP2X2", {
      orderDiscountPct: 10,
      items: {
        [p1.product_id]: { basePriceVnd: 120_000, lineDiscountPct: 25 }, // 90.000 / unit
        [p2.product_id]: { basePriceVnd: 650_000, lineDiscountPct: 0 }, // 650.000 / unit
      },
    });
    // Server stores discounted unit prices after 10% order discount: 81.000 x2 + 585.000 = 747.000
    transact((s) => {
      const target = s.orders.find((o) => o.order_code === "DH-CUP2X2")!;
      target.items[0]!.price_vnd = 81_000;
      target.items[0]!.line_value_vnd = 162_000;
      target.items[1]!.price_vnd = 585_000;
      target.items[1]!.line_value_vnd = 585_000;
      target.order_value_vnd = 747_000;
    });

    await lookup("DH-CUP2X2");
    // Refund value: the stored price (after the product and order discounts) times the quantity, 162.000 and 585.000.
    expect(await screen.findByTestId("item-refund-i1")).toHaveTextContent("162.000 ₫");
    expect(screen.getByTestId("item-refund-i2")).toHaveTextContent("585.000 ₫");
    expect(screen.queryByText(/Giá:|\/ chiếc|-25%|120\.000 ₫|180\.000 ₫|650\.000 ₫/)).not.toBeInTheDocument();
    expect(screen.queryByTestId("item-price-i1")).not.toBeInTheDocument();
    const summary = screen.getByTestId("buyer-order-summary");
    expect(summary).not.toHaveTextContent(/Tạm tính|Khuyến mãi|Tổng giá trị đơn/);
    expect(screen.queryByTestId("buyer-order-total")).not.toBeInTheDocument();
    expect(screen.getByTestId("buyer-refund-total")).toHaveTextContent("0 ₫");
    await userEvent.click(screen.getByRole("checkbox", { name: "Cốc gốm men lam" }));
    expect(screen.getByTestId("buyer-refund-total")).toHaveTextContent("162.000 ₫");
    await userEvent.click(screen.getByRole("checkbox", { name: "Tai nghe không dây" }));
    expect(screen.getByTestId("buyer-refund-total")).toHaveTextContent("747.000 ₫");
    localStorage.clear();
  });
});
