import type { BuyerOrderItem } from "@refundguard/contracts/types";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ProductPicker } from "./ProductPicker";

const p = (id: string, name: string, has_active_request = false): BuyerOrderItem => ({
  product_id: id,
  product_name: name,
  images: [{ url: "http://localhost/mock-assets/mug-01-1.svg" }],
  has_active_request,
});

describe("ProductPicker", () => {
  it("two products with one claimed → one enabled choice plus the claimed copy", async () => {
    const onPick = vi.fn();
    render(<ProductPicker items={[p("A", "Bình gốm men lam", true), p("B", "Bộ 6 chén men rạn")]} onPick={onPick} />);
    const claimed = screen.getByRole("radio", { name: /Bình gốm men lam/ });
    expect(claimed).toBeDisabled();
    expect(screen.getByText("Món này đã gửi yêu cầu")).toBeInTheDocument();
    const confirm = screen.getByRole("button", { name: "Đúng món này" });
    // Exactly one claimable product: preselected, still needs the confirm tap.
    expect(screen.getByRole("radio", { name: /Bộ 6 chén men rạn/ })).toBeChecked();
    await userEvent.click(confirm);
    expect(onPick).toHaveBeenCalledWith("B");
  });

  it("with several claimable products nothing is preselected", async () => {
    const onPick = vi.fn();
    render(<ProductPicker items={[p("A", "Bình"), p("B", "Chén")]} onPick={onPick} />);
    const confirm = screen.getByRole("button", { name: "Đúng món này" });
    expect(confirm).toBeDisabled();
    await userEvent.click(screen.getByRole("radio", { name: /Chén/ }));
    await userEvent.click(confirm);
    expect(onPick).toHaveBeenCalledWith("B");
  });
});
