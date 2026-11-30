import { expect, test, type Page } from "@playwright/test";
import { buyerClaims, shootAllBeats } from "./helpers";

/** Label of the first item card on the verdict page (the inbox row also has badges). */
const itemBadge = (page: Page) => page.getByTestId(/^item-card-/).first().getByTestId("label-badge");

async function sellerOpensLatest(page: Page, tab: "photo" | "c" = "photo") {
  await page.goto("/seller/login");
  await page.getByRole("button", { name: "Dùng tài khoản dùng thử" }).click();
  if (tab === "c") await page.getByRole("tab", { name: "Chưa xác thực bằng ảnh" }).click();
  const row = page.getByRole("link", { name: /Bộ 6 chén men rạn/ });
  await expect(row).toBeVisible();
  await row.click();
}

test("E-01 multi-line order: buyer claims line 2, seller refunds that item", async ({ page }) => {
  await buyerClaims(page, "all_pass");
  await shootAllBeats(page);
  await expect(page.getByText("Đã gửi, người bán sẽ phản hồi")).toBeVisible();
  await sellerOpensLatest(page);
  await expect(itemBadge(page)).toContainText("Đáng tin", { timeout: 15_000 });
  await page.getByRole("button", { name: "Hoàn tiền" }).click();
  await page.getByRole("button", { name: "Xác nhận: Hoàn tiền" }).click();
  await expect(page.getByText(/Đã quyết định:/)).toContainText("Hoàn tiền");
});

test("E-02 wrong gesture twice → never Đáng tin", async ({ page }) => {
  await buyerClaims(page, "wrong_gesture_twice");
  await shootAllBeats(page);
  await sellerOpensLatest(page);
  await expect(itemBadge(page)).toContainText("Cần thêm bằng chứng", { timeout: 15_000 });
  await expect(page.getByText("Nhịp 1 không đạt sau 2 lần chụp.").first()).toBeVisible();
});

test("E-03 late frame → Quá hạn, then retake", async ({ page }) => {
  await buyerClaims(page, "late_frame");
  await page.getByRole("button", { name: /Bật camera/ }).click();
  await page.getByRole("button", { name: "Chụp", exact: true }).click();
  await page.getByRole("button", { name: "Sang nhịp tiếp theo" }).click();
  await page.getByRole("button", { name: "Chụp", exact: true }).click();
  await expect(page.getByTestId("beat-outcome")).toHaveText("Quá hạn");
  await expect(page.getByRole("button", { name: "Chụp lại (lần 2)" })).toBeVisible();
});

test("E-12 not verifiable → no camera, Chưa xác thực bằng ảnh tab", async ({ page }) => {
  await buyerClaims(page, "all_pass", "Shop giao thiếu một món trong đơn.");
  await expect(page.getByText("Đã gửi, người bán sẽ phản hồi")).toBeVisible();
  await expect(page.locator("video")).toHaveCount(0);
  await sellerOpensLatest(page, "c");
  await expect(itemBadge(page)).toHaveText("Chưa xác thực bằng ảnh");
});
