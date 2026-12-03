import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { sellerHandlers } from "@/mocks/handlers/seller";
import { clearJar, setSellerCookie } from "@/mocks/jar";
import { getState, resetStore, transact, updateSettings } from "@/mocks/store";
import { renderRoutes } from "@/test/render";
import ProductsPage, { PRODUCT_LOCKED_VI } from "./ProductsPage";

const server = setupServer(...sellerHandlers);
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
beforeEach(() => {
  resetStore();
  clearJar();
  updateSettings({ latency: "fast", scenario: "all_pass" });
  setSellerCookie({ shop_id: "k7m4q2xa" });
  vi.spyOn(window, "confirm").mockReturnValue(true);
});
afterEach(() => {
  server.resetHandlers();
  vi.restoreAllMocks();
});
afterAll(() => server.close());

const open = () => renderRoutes([{ path: "/seller/products", element: <ProductsPage /> }], "/seller/products");
const idOf = (name: string) => getState().products.find((p) => p.name === name)!.product_id;
const card = async (name: string) => within(await screen.findByTestId(`product-card-${idOf(name)}`));

describe("ProductsPage", () => {
  it("a product used by an order has Sửa and Xóa locked, with the note; one used by no order has both open", async () => {
    open();
    const used = await card("Bình gốm men lam");
    expect(used.getByRole("button", { name: "Sửa" })).toBeDisabled();
    expect(used.getByRole("button", { name: "Xóa" })).toBeDisabled();
    expect(used.getByText(PRODUCT_LOCKED_VI)).toBeInTheDocument();
    expect(PRODUCT_LOCKED_VI).toBe("Sản phẩm đã có trong đơn hàng nên không sửa hay xóa được.");
    const free = await card("Đĩa gốm men ngọc");
    expect(free.getByRole("button", { name: "Sửa" })).toBeEnabled();
    expect(free.getByRole("button", { name: "Xóa" })).toBeEnabled();
    expect(free.queryByText(PRODUCT_LOCKED_VI)).not.toBeInTheDocument();
  });

  it("Sửa opens the form with the current values; saving sends only what changed (PATCH) and the list shows it", async () => {
    open();
    const free = await card("Đĩa gốm men ngọc");
    await userEvent.click(free.getByRole("button", { name: "Sửa" }));
    const form = within(screen.getByTestId("product-edit-form"));
    expect(form.getByLabelText("Tên sản phẩm")).toHaveValue("Đĩa gốm men ngọc");
    expect(form.getByLabelText("Giá (VND)")).toHaveValue("280000");
    expect(form.getByRole("button", { name: "Lưu thay đổi" })).toBeDisabled(); // nothing changed yet
    await userEvent.clear(form.getByLabelText("Giá (VND)"));
    await userEvent.type(form.getByLabelText("Giá (VND)"), "300000");
    await userEvent.click(form.getByRole("button", { name: "Lưu thay đổi" }));
    await waitFor(() => expect(screen.queryByTestId("product-edit-form")).not.toBeInTheDocument());
    expect(await screen.findByText("300.000 ₫")).toBeInTheDocument();
    const saved = getState().products.find((p) => p.name === "Đĩa gốm men ngọc")!;
    expect(saved.price_vnd).toBe(300_000);
    expect(saved.images).toHaveLength(1);
  });

  it("dropping the only photo without adding one blocks the save", async () => {
    open();
    await userEvent.click((await card("Đĩa gốm men ngọc")).getByRole("button", { name: "Sửa" }));
    const form = within(screen.getByTestId("product-edit-form"));
    await userEvent.click(form.getByRole("button", { name: "Bỏ ảnh" }));
    expect(form.getByText("Sản phẩm cần ít nhất 1 ảnh gốc.")).toBeInTheDocument();
    expect(form.getByRole("button", { name: "Lưu thay đổi" })).toBeDisabled();
    await userEvent.click(form.getByRole("button", { name: "Giữ lại" }));
    expect(form.queryByText("Sản phẩm cần ít nhất 1 ảnh gốc.")).not.toBeInTheDocument();
  });

  it("Xóa asks first, then deletes the product", async () => {
    open();
    const free = await card("Đĩa gốm men ngọc");
    await userEvent.click(free.getByRole("button", { name: "Xóa" }));
    expect(window.confirm).toHaveBeenCalledWith("Xóa sản phẩm này? Không hoàn tác được.");
    await waitFor(() => expect(screen.queryByText("Đĩa gốm men ngọc")).not.toBeInTheDocument());
    expect(getState().products.some((p) => p.name === "Đĩa gốm men ngọc")).toBe(false);
  });

  it("409 product_in_use on Xóa (an order took the product after the list loaded): shows the sentence and locks the card", async () => {
    open();
    const free = await card("Đĩa gốm men ngọc");
    transact((s) => {
      const p = s.products.find((x) => x.name === "Đĩa gốm men ngọc")!;
      const order = s.orders[0]!;
      order.items.push({ item_id: "i9", product_id: p.product_id, product_name: p.name, price_vnd: p.price_vnd, quantity: 1, line_value_vnd: p.price_vnd });
    });
    await userEvent.click(free.getByRole("button", { name: "Xóa" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(PRODUCT_LOCKED_VI);
    await waitFor(async () => expect((await card("Đĩa gốm men ngọc")).getByRole("button", { name: "Sửa" })).toBeDisabled());
    expect(getState().products.some((p) => p.name === "Đĩa gốm men ngọc")).toBe(true);
  });

  it("409 product_in_use on Lưu thay đổi: the form closes and the sentence shows", async () => {
    open();
    await userEvent.click((await card("Đĩa gốm men ngọc")).getByRole("button", { name: "Sửa" }));
    transact((s) => {
      const p = s.products.find((x) => x.name === "Đĩa gốm men ngọc")!;
      s.orders[0]!.items.push({ item_id: "i9", product_id: p.product_id, product_name: p.name, price_vnd: p.price_vnd, quantity: 1, line_value_vnd: p.price_vnd });
    });
    const form = within(screen.getByTestId("product-edit-form"));
    await userEvent.type(form.getByLabelText("Tên sản phẩm"), " mới");
    await userEvent.click(form.getByRole("button", { name: "Lưu thay đổi" }));
    await waitFor(() => expect(screen.queryByTestId("product-edit-form")).not.toBeInTheDocument());
    expect(within(await screen.findByTestId(`product-card-${idOf("Đĩa gốm men ngọc")}`)).getByRole("alert")).toHaveTextContent(PRODUCT_LOCKED_VI);
  });
});

describe("ProductsPage quick search (G1)", () => {
  const box = () => screen.getByRole("searchbox", { name: "Tìm theo tên sản phẩm" });
  const cards = () => screen.getAllByTestId(/^product-card-/);

  it("matches without accents or case: chen finds Bộ 6 chén men rạn", async () => {
    open();
    await card("Bộ 6 chén men rạn");
    expect(box()).toHaveAttribute("type", "search");
    expect(box()).toHaveAttribute("placeholder", "Tìm theo tên sản phẩm");
    await userEvent.type(box(), "CHEN");
    expect(cards()).toHaveLength(1);
    expect(cards()[0]).toHaveTextContent("Bộ 6 chén men rạn");
    await userEvent.clear(box());
    await userEvent.type(box(), "dia gom");
    expect(cards()).toHaveLength(1);
    expect(cards()[0]).toHaveTextContent("Đĩa gốm men ngọc");
    await userEvent.clear(box());
    expect(cards()).toHaveLength(6);
  });

  it("no match says Không tìm thấy", async () => {
    open();
    await card("Bộ 6 chén men rạn");
    await userEvent.type(box(), "xyz");
    expect(screen.getByText("Không tìm thấy")).toBeInTheDocument();
    expect(screen.queryByTestId(/^product-card-/)).not.toBeInTheDocument();
  });
});
