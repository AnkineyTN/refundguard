import { expect, test } from "@playwright/test";
import { createCupOrder, sellerLogin, shot } from "./helpers";

test("W04 seller: order with a line of quantity 3 → edit it → delete it; an order with a request is locked", async ({ page }) => {
  await sellerLogin(page, { reset: true });
  const code = await createCupOrder(page);
  const card = page.getByTestId(`order-card-${code}`);
  await expect(card).toContainText("360.000 ₫");
  await expect(card.getByRole("button", { name: "Sửa", exact: true })).toBeEnabled();
  await expect(card.getByRole("button", { name: "Xóa", exact: true })).toBeEnabled();

  // The orders tab says nothing about refunds; DH-TRIAL2 has a request and is locked.
  const locked = page.getByTestId("order-card-DH-TRIAL2");
  await expect(locked.getByRole("button", { name: "Sửa", exact: true })).toBeDisabled();
  await expect(locked.getByRole("button", { name: "Xóa", exact: true })).toBeDisabled();
  await expect(locked).toContainText("Đơn đã có yêu cầu hoàn hàng nên không sửa hay xóa được.");
  await expect(page.getByText("Chưa có yêu cầu")).toHaveCount(0);
  await expect(locked).not.toContainText(/Đáng tin|Nghi giả|Cần thêm bằng chứng|Đã có kết luận|Chưa xác thực bằng ảnh/);
  await shot(page, "seller-orders");

  // Edit: one cup less, plus another product; the code stays.
  await card.getByRole("button", { name: "Sửa", exact: true }).click();
  const edit = card.getByTestId("order-edit-form");
  await expect(edit.getByLabel("Mã đơn")).toHaveValue(code);
  await expect(edit.getByLabel("Mã đơn")).toHaveAttribute("readonly", "");
  await expect(edit.getByLabel("Số lượng dòng 1", { exact: true })).toHaveValue("3");
  await edit.getByRole("button", { name: "Giảm số lượng dòng 1" }).click();
  await edit.getByRole("button", { name: "Thêm sản phẩm" }).click();
  await edit.getByLabel("Sản phẩm dòng 2").selectOption({ label: "Đĩa gốm men ngọc" });
  await expect(edit.getByTestId("order-total")).toHaveText("520.000 ₫");
  await edit.getByRole("button", { name: "Lưu thay đổi" }).click();
  await expect(card.getByTestId("order-edit-form")).toHaveCount(0);
  await expect(card.getByTestId("order-line-row").nth(0)).toContainText("Cốc gốm men lamSL: 2");
  await expect(card.getByTestId("order-line-row").nth(1)).toContainText("Đĩa gốm men ngọcSL: 1");
  await expect(card.getByTestId("order-value")).toHaveText("520.000 ₫");
  await expect(card.getByText(code, { exact: true })).toBeVisible();

  // Delete (the order has no request).
  page.once("dialog", (d) => void d.accept());
  await card.getByRole("button", { name: "Xóa", exact: true }).click();
  await expect(page.getByTestId(`order-card-${code}`)).toHaveCount(0);
});

test("W04 seller: a product used by an order is locked; an unused one can be edited and deleted", async ({ page }) => {
  await sellerLogin(page, { reset: true });
  await page.getByRole("link", { name: "Sản phẩm", exact: true }).click();
  // Pick a card by its own test id before touching it: once a card is in edit mode its name is only in an input's
  // value, so a filter on text no longer finds it.
  const cardOf = async (name: string) => {
    const id = await page.locator('[data-testid^="product-card-"]', { hasText: name }).getAttribute("data-testid");
    return page.getByTestId(id!);
  };
  const used = await cardOf("Bình gốm men lam");
  await expect(used.getByRole("button", { name: "Sửa", exact: true })).toBeDisabled();
  await expect(used.getByRole("button", { name: "Xóa", exact: true })).toBeDisabled();
  await expect(used).toContainText("Sản phẩm đã có trong đơn hàng nên không sửa hay xóa được.");

  const free = await cardOf("Đĩa gốm men ngọc");
  await free.getByRole("button", { name: "Sửa", exact: true }).click();
  const edit = free.getByTestId("product-edit-form");
  await edit.getByLabel("Giá (VND)").fill("300000");
  await edit.getByRole("button", { name: "Lưu thay đổi" }).click();
  await expect(free).toContainText("300.000 ₫");
  await shot(page, "seller-products");
  page.once("dialog", (d) => void d.accept());
  await free.getByRole("button", { name: "Xóa", exact: true }).click();
  await expect(page.getByText("Đĩa gốm men ngọc")).toHaveCount(0);
});
