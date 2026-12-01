import type { Product } from "@refundguard/contracts/types";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/errors";
import { OrderForm } from "./OrderForm";

const products: Product[] = Array.from({ length: 3 }, (_, i) => ({
  product_id: `01KB2X9R4M7P3Q5S8T2V6W0Y${"ABC"[i]}A`,
  name: `Sản phẩm ${i + 1}`,
  price_vnd: (i + 1) * 100_000,
  images: [],
  created_at: "2026-11-29T08:00:00.000Z",
  is_sample: false,
  in_use: false,
}));

const form = (over: Partial<Parameters<typeof OrderForm>[0]> = {}) => (
  <OrderForm products={products} suggestedCode="DH-ABC234" onSubmit={vi.fn()} pending={false} error={null} {...over} />
);

describe("OrderForm", () => {
  it("lines may repeat a product; price defaults to the product's and can be edited; total is the sum", async () => {
    const onSubmit = vi.fn();
    render(form({ onSubmit }));
    expect(screen.getByLabelText("Mã đơn")).toHaveValue("DH-ABC234");
    expect(screen.getAllByTestId("order-line")).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: "Thêm món" }));
    await userEvent.click(screen.getByRole("button", { name: "Thêm món" }));
    await userEvent.selectOptions(screen.getByLabelText("Sản phẩm dòng 3"), "Sản phẩm 2");
    expect(screen.getByLabelText("Giá dòng 3")).toHaveValue("200000");
    const price2 = screen.getByLabelText("Giá dòng 2");
    await userEvent.clear(price2);
    await userEvent.type(price2, "80000");
    expect(screen.getByTestId("order-total")).toHaveTextContent("380.000 ₫");
    await userEvent.click(screen.getByRole("button", { name: "Tạo đơn" }));
    expect(onSubmit).toHaveBeenCalledWith({
      order_code: "DH-ABC234",
      items: [{ product_id: products[0]!.product_id }, { product_id: products[0]!.product_id, price_vnd: 80_000 }, { product_id: products[1]!.product_id }],
    });
  });

  it("needs at least one line and stops at 10", async () => {
    render(form());
    await userEvent.click(screen.getByRole("button", { name: "Xoá dòng 1" }));
    expect(screen.getByRole("button", { name: "Tạo đơn" })).toBeDisabled();
    for (let i = 0; i < 10; i++) await userEvent.click(screen.getByRole("button", { name: "Thêm món" }));
    expect(screen.getAllByTestId("order-line")).toHaveLength(10);
    expect(screen.getByRole("button", { name: "Thêm món" })).toBeDisabled();
    expect(screen.getByText("Tối đa 10 món mỗi đơn.")).toBeInTheDocument();
  });

  it("a price of 0 blocks the submit", async () => {
    render(form());
    await userEvent.clear(screen.getByLabelText("Giá dòng 1"));
    await userEvent.type(screen.getByLabelText("Giá dòng 1"), "0");
    expect(screen.getByRole("button", { name: "Tạo đơn" })).toBeDisabled();
  });

  it("order_code_taken shows a field error", () => {
    render(form({ suggestedCode: "DH-7K2Q9M", error: new ApiError(409, "order_code_taken", "Mã đơn này đã có trong shop.") }));
    expect(screen.getByText("Mã đơn đã có trong shop.")).toBeInTheDocument();
  });
});
