import { expect, test } from "@playwright/test";

const JPEG = Buffer.from(
  "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q==",
  "base64",
);

test("B3 seller: demo login → product with photo → multi-product order → buyer sees both", async ({ page }) => {
  await page.goto("/seller/login?reset=1&latency=fast");
  await page.getByRole("button", { name: "Dùng tài khoản dùng thử" }).click();
  await expect(page).toHaveURL(/\/seller\/requests$/);

  await page.getByRole("link", { name: "Sản phẩm" }).click();
  await page.getByLabel("Tên sản phẩm").fill("Lọ hoa men xanh");
  await page.getByLabel(/Ảnh gốc/).setInputFiles({ name: "lo-hoa.jpg", mimeType: "image/jpeg", buffer: JPEG });
  await page.getByRole("button", { name: "Thêm sản phẩm" }).click();
  await expect(page.getByText("Lọ hoa men xanh")).toBeVisible();

  await page.getByRole("link", { name: "Đơn hàng" }).click();
  const code = await page.getByLabel("Mã đơn").inputValue();
  expect(code).toMatch(/^DH-[A-Z0-9]{6}$/);
  await page.getByRole("checkbox", { name: "Lọ hoa men xanh" }).check();
  await page.getByRole("checkbox", { name: "Bình gốm men lam" }).check();
  await page.getByRole("button", { name: "Tạo đơn", exact: true }).click();
  await expect(page.getByText(code)).toBeVisible();

  await page.getByRole("button", { name: "Tạo đơn dùng thử" }).click();
  await expect(page.getByText("Đơn dùng thử").first()).toBeVisible();

  await page.getByRole("link", { name: "Link shop" }).click();
  await expect(page.getByText(/\/s\/k7m4q2xa$/)).toBeVisible();

  await page.goto("/s/k7m4q2xa");
  await page.getByLabel("Mã đơn hàng").fill(code);
  await page.getByRole("button", { name: "Tra mã đơn" }).click();
  await expect(page.getByRole("radio")).toHaveCount(2);
  await expect(page.getByRole("radio", { name: "Lọ hoa men xanh" })).toBeEnabled();
});
