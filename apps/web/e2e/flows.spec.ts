import { expect, test, type Page } from "@playwright/test";
import { buyerClaims, fillBuyerAndSend, openLatestSubmission, sellerLogin, shootAllBeats } from "./helpers";

/** Label of the first item card on the verdict page (the inbox row also has badges). */
const itemBadge = (page: Page) => page.getByTestId(/^item-card-/).first().getByTestId("label-badge");

/** Requests tab → the order the buyer claimed on → its latest submission → the verdict page. */
async function sellerOpensLatest(page: Page, tab: "photo" | "c" = "photo") {
  await sellerLogin(page);
  if (tab === "c") await page.getByRole("tab", { name: "Chưa xác thực bằng ảnh" }).click();
  await openLatestSubmission(page, "DH-7K2Q9M");
}

test("E-01 multi-line order: buyer claims line 2, seller refunds that item", async ({ page }) => {
  await buyerClaims(page, "all_pass");
  await shootAllBeats(page);
  await expect(page.getByText("Đã gửi, người bán sẽ phản hồi")).toBeVisible();
  await sellerOpensLatest(page);
  await expect(itemBadge(page)).toContainText("Đáng tin", { timeout: 15_000 });
  await page.getByRole("button", { name: "Hoàn tiền" }).click();
  await page.getByRole("button", { name: "Gửi quyết định cho 1 sản phẩm" }).click();
  // F5: every decision is confirmed first; it is sent by email and cannot be changed.
  await page.getByRole("dialog", { name: "Gửi quyết định?" }).getByRole("button", { name: "Gửi", exact: true }).click();
  await expect(page.getByTestId("decided")).toContainText("Hoàn tiền");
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
  await buyerClaims(page, "all_pass", "Shop giao thiếu một sản phẩm trong đơn.");
  await expect(page.getByText("Đã gửi, người bán sẽ phản hồi")).toBeVisible();
  await expect(page.locator("video")).toHaveCount(0);
  await sellerOpensLatest(page, "c");
  await expect(itemBadge(page)).toHaveText("Chưa xác thực bằng ảnh");
});

test("E-01 broken + missing in one request: 3 beats, seller sees both items and decides both at once", async ({ page }) => {
  await page.goto("/s/k7m4q2xa?reset=1&latency=fast");
  await page.getByLabel("Mã đơn hàng").fill("DH-7K2Q9M");
  await page.getByRole("button", { name: "Xác nhận" }).click();
  await page.getByRole("checkbox", { name: "Bình gốm men lam", exact: true }).check();
  await page.getByLabel("Sản phẩm này gặp vấn đề gì?").nth(0).fill("Bình bị vỡ ở miệng.");
  await page.getByRole("checkbox", { name: "Bộ 6 chén men rạn", exact: true }).check();
  await page.getByLabel("Sản phẩm này gặp vấn đề gì?").nth(1).fill("Shop giao thiếu hàng.");
  await fillBuyerAndSend(page);
  await expect(page.getByTestId("claimed-items")).toContainText("2 sản phẩm");
  await expect(page.getByText("Chụp sản phẩm theo 3 nhịp")).toBeVisible();
  await shootAllBeats(page);
  await sellerLogin(page);
  await openLatestSubmission(page, "DH-7K2Q9M");
  await expect(page.getByTestId("item-summary").getByRole("listitem")).toHaveCount(2);
  await expect(itemBadge(page)).toContainText("Đáng tin", { timeout: 15_000 });
  await page.getByTestId("item-card-i1").getByRole("button", { name: "Hoàn tiền" }).click();
  await page.getByTestId("item-card-i2").getByRole("button", { name: "Từ chối" }).click();
  await expect(page.getByTestId("decision-chip-i1")).toContainText("Hoàn tiền");
  await expect(page.getByTestId("decision-chip-i2")).toContainText("Từ chối");
  await page.getByRole("button", { name: "Gửi quyết định cho 2 sản phẩm" }).click();
  // F5: every decision is confirmed first; it is sent by email and cannot be changed.
  await page.getByRole("dialog", { name: "Gửi quyết định?" }).getByRole("button", { name: "Gửi", exact: true }).click();
  await expect(page.getByTestId("email-status-i1")).toContainText("Đã gửi email");
  await expect(page.getByTestId("email-status-i2")).toContainText("Đã gửi email");
  await expect(page.getByTestId("item-card-i2").getByTestId("decided")).toContainText("Từ chối");
  await expect(page.getByTestId("item-card-i1").getByTestId("decided")).toContainText("Hoàn tiền");
});
