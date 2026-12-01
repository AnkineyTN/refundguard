import type { Order, Product } from "@refundguard/contracts/types";
import { render, screen, within } from "@testing-library/react";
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

const qty = (n: number) => screen.getByLabelText(`Số lượng dòng ${n}`);

describe("OrderForm", () => {
  it("each line is a different product with a quantity; the price is of one unit; line totals and the order total follow", async () => {
    const onSubmit = vi.fn();
    render(form({ onSubmit }));
    expect(screen.getByLabelText("Mã đơn")).toHaveValue("DH-ABC234");
    expect(screen.getAllByTestId("order-line")).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: "Thêm sản phẩm" }));
    await userEvent.click(screen.getByRole("button", { name: "Thêm sản phẩm" }));
    // The next free product is picked for a new line, so the three lines are products 1, 2, 3.
    expect(screen.getByLabelText("Sản phẩm dòng 2")).toHaveValue(products[1]!.product_id);
    expect(screen.getByLabelText("Sản phẩm dòng 3")).toHaveValue(products[2]!.product_id);
    await userEvent.click(screen.getByRole("button", { name: "Tăng số lượng dòng 3" }));
    await userEvent.click(screen.getByRole("button", { name: "Tăng số lượng dòng 3" }));
    expect(qty(3)).toHaveValue("3");
    expect(within(screen.getAllByTestId("order-line")[2]!).getByTestId("line-total")).toHaveTextContent("900.000 ₫");
    const price2 = screen.getByLabelText("Giá dòng 2");
    await userEvent.clear(price2);
    await userEvent.type(price2, "80000");
    // 100.000 x 1 + 80.000 x 1 + 300.000 x 3
    expect(screen.getByTestId("order-total")).toHaveTextContent("1.080.000 ₫");
    await userEvent.click(screen.getByRole("button", { name: "Tạo đơn" }));
    expect(onSubmit).toHaveBeenCalledWith({
      order_code: "DH-ABC234",
      items: [
        { product_id: products[0]!.product_id, quantity: 1 },
        { product_id: products[1]!.product_id, quantity: 1, price_vnd: 80_000 },
        { product_id: products[2]!.product_id, quantity: 3 },
      ],
    });
  });

  it("a product already on a line is not offered again, and Thêm sản phẩm stops when none is left", async () => {
    render(form());
    expect(within(screen.getByLabelText("Sản phẩm dòng 1")).getAllByRole("option")).toHaveLength(3);
    await userEvent.click(screen.getByRole("button", { name: "Thêm sản phẩm" }));
    const line1 = within(screen.getByLabelText("Sản phẩm dòng 1")).getAllByRole("option");
    const line2 = within(screen.getByLabelText("Sản phẩm dòng 2")).getAllByRole("option");
    expect(line1.map((o) => o.textContent)).toEqual(["Sản phẩm 1", "Sản phẩm 3"]);
    expect(line2.map((o) => o.textContent)).toEqual(["Sản phẩm 2", "Sản phẩm 3"]);
    await userEvent.click(screen.getByRole("button", { name: "Thêm sản phẩm" }));
    expect(screen.getByRole("button", { name: "Thêm sản phẩm" })).toBeDisabled();
    expect(screen.getByText("Đã chọn hết sản phẩm của shop.")).toBeInTheDocument();
    // Dropping line 3 frees product 3; moving line 1 to it frees product 1 for line 2.
    await userEvent.click(screen.getByRole("button", { name: "Bỏ dòng 3" }));
    await userEvent.selectOptions(screen.getByLabelText("Sản phẩm dòng 1"), "Sản phẩm 3");
    expect(screen.getByLabelText("Giá dòng 1")).toHaveValue("300000");
    expect(within(screen.getByLabelText("Sản phẩm dòng 2")).getAllByRole("option").map((o) => o.textContent)).toEqual(["Sản phẩm 1", "Sản phẩm 2"]);
  });

  it("the - and + buttons stay in 1–99: - is locked at 1, + at 99", async () => {
    render(form());
    expect(qty(1)).toHaveValue("1");
    expect(screen.getByRole("button", { name: "Giảm số lượng dòng 1" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Tăng số lượng dòng 1" }));
    expect(qty(1)).toHaveValue("2");
    expect(screen.getByRole("button", { name: "Giảm số lượng dòng 1" })).toBeEnabled();
    await userEvent.clear(qty(1));
    await userEvent.type(qty(1), "98");
    await userEvent.click(screen.getByRole("button", { name: "Tăng số lượng dòng 1" }));
    expect(qty(1)).toHaveValue("99");
    expect(screen.getByRole("button", { name: "Tăng số lượng dòng 1" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Giảm số lượng dòng 1" }));
    expect(qty(1)).toHaveValue("98");
  });

  it("a typed quantity outside 1–99 snaps to the nearest limit; an emptied box goes back to 1 on leaving it", async () => {
    const onSubmit = vi.fn();
    render(form({ onSubmit }));
    await userEvent.clear(qty(1));
    await userEvent.type(qty(1), "150");
    expect(qty(1)).toHaveValue("99");
    await userEvent.clear(qty(1));
    await userEvent.type(qty(1), "0");
    expect(qty(1)).toHaveValue("1");
    await userEvent.clear(qty(1));
    expect(screen.getByRole("button", { name: "Tạo đơn" })).toBeDisabled();
    await userEvent.tab();
    expect(qty(1)).toHaveValue("1");
    await userEvent.type(screen.getByLabelText("Giá dòng 1"), "0");
    await userEvent.clear(qty(1));
    await userEvent.type(qty(1), "7x");
    expect(qty(1)).toHaveValue("7");
    expect(screen.getByTestId("order-total")).toHaveTextContent("7.000.000 ₫");
  });

  it("needs at least one line and stops at 10", async () => {
    const many = Array.from({ length: 12 }, (_, i) => ({ ...products[0]!, product_id: `01KB2X9R4M7P3Q5S8T2V6W${String(i).padStart(4, "0")}`, name: `SP ${i + 1}` }));
    render(form({ products: many }));
    await userEvent.click(screen.getByRole("button", { name: "Bỏ dòng 1" }));
    expect(screen.getByRole("button", { name: "Tạo đơn" })).toBeDisabled();
    for (let i = 0; i < 10; i++) await userEvent.click(screen.getByRole("button", { name: "Thêm sản phẩm" }));
    expect(screen.getAllByTestId("order-line")).toHaveLength(10);
    expect(screen.getByRole("button", { name: "Thêm sản phẩm" })).toBeDisabled();
    expect(screen.getByText("Tối đa 10 sản phẩm mỗi đơn.")).toBeInTheDocument();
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

  it("edit mode starts from the order's lines, keeps the code fixed and sends the new lines", async () => {
    const order: Order = {
      order_code: "DH-EDIT01",
      items: [
        { item_id: "i1", product_id: products[0]!.product_id, product_name: "Sản phẩm 1", price_vnd: 90_000, quantity: 3, line_value_vnd: 270_000 },
        { item_id: "i2", product_id: products[1]!.product_id, product_name: "Sản phẩm 2", price_vnd: 200_000, quantity: 1, line_value_vnd: 200_000 },
      ],
      order_value_vnd: 470_000,
      created_at: "2026-11-29T08:00:00.000Z",
      is_trial: false,
      has_requests: false,
      active_requests: [],
    };
    const onSubmit = vi.fn();
    render(form({ order, onSubmit, onCancel: vi.fn() }));
    expect(screen.getByLabelText("Mã đơn")).toHaveValue("DH-EDIT01");
    expect(screen.getByLabelText("Mã đơn")).toHaveAttribute("readonly");
    expect(qty(1)).toHaveValue("3");
    expect(screen.getByLabelText("Giá dòng 1")).toHaveValue("90000");
    expect(screen.getByTestId("order-total")).toHaveTextContent("470.000 ₫");
    await userEvent.click(screen.getByRole("button", { name: "Tăng số lượng dòng 2" }));
    await userEvent.click(screen.getByRole("button", { name: "Lưu thay đổi" }));
    expect(onSubmit).toHaveBeenCalledWith({
      order_code: "DH-EDIT01",
      items: [
        { product_id: products[0]!.product_id, quantity: 3, price_vnd: 90_000 },
        { product_id: products[1]!.product_id, quantity: 2 },
      ],
    });
    expect(screen.getByRole("button", { name: "Hủy" })).toBeInTheDocument();
  });
});
