import { expect, test } from "@playwright/test";

const JPEG = Buffer.from(
  "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q==",
  "base64",
);

test("B3 seller: demo login → product with price and photo → order with three different products → buyer sees every line", async ({ page }) => {
  await page.goto("/seller/login?reset=1&latency=fast");
  await page.getByRole("button", { name: "Dùng tài khoản dùng thử" }).click();
  await expect(page).toHaveURL(/\/seller\/requests$/);

  await page.getByRole("link", { name: "Sản phẩm" }).click();
  await page.getByLabel("Tên sản phẩm", { exact: true }).fill("Lọ hoa men xanh");
  await page.getByLabel("Giá (VND)").fill("320000");
  await page.getByLabel(/Ảnh gốc/).setInputFiles({ name: "lo-hoa.jpg", mimeType: "image/jpeg", buffer: JPEG });
  await page.getByRole("button", { name: "Thêm sản phẩm" }).click();
  await expect(page.getByText("Lọ hoa men xanh")).toBeVisible();
  await expect(page.getByText("320.000 ₫").first()).toBeVisible();

  await page.getByRole("link", { name: "Đơn hàng" }).click();
  const code = await page.getByLabel("Mã đơn", { exact: true }).inputValue();
  expect(code).toMatch(/^DH-[A-Z0-9]{6}$/);
  const form = page.getByTestId("order-form");
  await form.getByLabel("Sản phẩm dòng 1").selectOption({ label: "Lọ hoa men xanh" });
  await form.getByRole("button", { name: "Thêm sản phẩm" }).click();
  await form.getByLabel("Sản phẩm dòng 2").selectOption({ label: "Cốc gốm men lam" });
  await form.getByRole("button", { name: "Thêm sản phẩm" }).click();
  await form.getByLabel("Sản phẩm dòng 3").selectOption({ label: "Bình gốm men lam" });
  await expect(form.getByTestId("order-total")).toHaveText("1.290.000 ₫");
  await form.getByRole("button", { name: "Tạo đơn", exact: true }).click();
  await expect(page.getByText(code)).toBeVisible();

  await page.getByRole("button", { name: "Tạo đơn dùng thử" }).click();
  await expect(page.getByText("Đơn dùng thử").first()).toBeVisible();

  await page.getByRole("link", { name: "Link shop" }).click();
  await expect(page.getByText(/\/s\/k7m4q2xa$/)).toBeVisible();

  await page.goto("/s/k7m4q2xa");
  await page.getByLabel("Mã đơn hàng").fill(code);
  await page.getByRole("button", { name: "Xác nhận" }).click();
  await expect(page.getByRole("checkbox", { name: /Lọ hoa men xanh|Cốc gốm men lam|Bình gốm men lam/ })).toHaveCount(3);
  await expect(page.getByRole("checkbox", { name: "Lọ hoa men xanh" })).toBeEnabled();
});
