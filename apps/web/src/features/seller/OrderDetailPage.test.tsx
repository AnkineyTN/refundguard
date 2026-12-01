import { screen } from "@testing-library/react";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { saveOrderDiscountMeta } from "@/lib/orderDiscounts";
import { sellerHandlers } from "@/mocks/handlers/seller";
import { clearJar, setSellerCookie } from "@/mocks/jar";
import { getState, resetStore, transact, updateSettings } from "@/mocks/store";
import { renderRoutes } from "@/test/render";
import OrderDetailPage from "./OrderDetailPage";

const server = setupServer(...sellerHandlers);
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
beforeEach(() => {
  localStorage.clear();
  resetStore();
  clearJar();
  updateSettings({ latency: "fast", scenario: "all_pass" });
  setSellerCookie({ shop_id: "k7m4q2xa" });
});
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

describe("OrderDetailPage", () => {
  it("shows original item prices, per-item discount, order voucher/discount, and final order value", async () => {
    const order = getState().orders.find((o) => o.order_code === "DH-CUP2X2")!;
    const p1 = order.items[0]!;
    const p2 = order.items[1]!;
    // Simulate: item 1 (120.000 x2) has 10% product discount -> 108.000/ea, item 2 (650.000) has 0%, order voucher 10% -> total 779.400
    saveOrderDiscountMeta("DH-CUP2X2", {
      orderDiscountPct: 10,
      items: {
        [p1.product_id]: { basePriceVnd: 120_000, lineDiscountPct: 10 },
        [p2.product_id]: { basePriceVnd: 650_000, lineDiscountPct: 0 },
      },
    });
    transact((s) => {
      const target = s.orders.find((o) => o.order_code === "DH-CUP2X2")!;
      target.items[0]!.price_vnd = 97_200;
      target.items[0]!.line_value_vnd = 194_400;
      target.items[1]!.price_vnd = 585_000;
      target.items[1]!.line_value_vnd = 585_000;
      target.order_value_vnd = 779_400;
    });

    renderRoutes([{ path: "/seller/orders/:orderCode", element: <OrderDetailPage /> }], "/seller/orders/DH-CUP2X2");

    expect(await screen.findByText(/Chi tiết đơn/)).toBeInTheDocument();
    expect(screen.getByTestId("detail-original-total")).toHaveTextContent("890.000 ₫");
    expect(screen.getByText(/Khuyến mãi từng sản phẩm/)).toBeInTheDocument();
    expect(screen.getByText(/Voucher \/ Giảm giá đơn \(10%\)/)).toBeInTheDocument();
    expect(screen.getByTestId("detail-order-value")).toHaveTextContent("779.400 ₫");
    expect(screen.getByRole("button", { name: "Sửa" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Xóa" })).toBeEnabled();
  });

  it("locks Sửa and Xóa when the order already has a request", async () => {
    renderRoutes([{ path: "/seller/orders/:orderCode", element: <OrderDetailPage /> }], "/seller/orders/DH-TRIAL2");
    expect(await screen.findByText(/Chi tiết đơn/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sửa" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Xóa" })).toBeDisabled();
  });
});
