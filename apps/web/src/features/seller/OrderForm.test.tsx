import type { Product } from "@refundguard/contracts/types";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/errors";
import { OrderForm } from "./OrderForm";

const products: Product[] = Array.from({ length: 11 }, (_, i) => ({
  product_id: `01KB2X9R4M7P3Q5S8T2V6W0Y${"ABCDEFGHJKM"[i]}A`,
  name: `Sản phẩm ${i + 1}`,
  images: [],
  created_at: "2026-11-29T08:00:00.000Z",
  is_sample: false,
}));

describe("OrderForm", () => {
  it("order form requires ≥1 product", async () => {
    const onSubmit = vi.fn();
    render(<OrderForm products={products} suggestedCode="DH-ABC234" onSubmit={onSubmit} pending={false} error={null} />);
    expect(screen.getByLabelText("Mã đơn")).toHaveValue("DH-ABC234");
    const submit = screen.getByRole("button", { name: "Tạo đơn" });
    expect(submit).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox", { name: "Sản phẩm 2" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Sản phẩm 1" }));
    await userEvent.type(screen.getByLabelText(/Giá trị đơn/), "350000");
    await userEvent.click(submit);
    expect(onSubmit).toHaveBeenCalledWith({ order_code: "DH-ABC234", product_ids: [products[1]!.product_id, products[0]!.product_id], order_value_vnd: 350000 });
  });

  it("selecting 11 products is blocked", async () => {
    render(<OrderForm products={products} suggestedCode="DH-ABC234" onSubmit={vi.fn()} pending={false} error={null} />);
    for (let i = 0; i < 10; i++) await userEvent.click(screen.getByRole("checkbox", { name: `Sản phẩm ${i + 1}` }));
    expect(screen.getByRole("checkbox", { name: "Sản phẩm 11" })).toBeDisabled();
    expect(screen.getByText("Tối đa 10 món mỗi đơn.")).toBeInTheDocument();
  });

  it("order_code_taken shows a field error", () => {
    render(
      <OrderForm products={products} suggestedCode="DH-7K2Q9M" onSubmit={vi.fn()} pending={false} error={new ApiError(409, "order_code_taken", "Mã đơn này đã có trong shop.")} />,
    );
    expect(screen.getByText("Mã đơn này đã có trong shop.")).toBeInTheDocument();
  });
});
