import { expect, test, type Page } from "@playwright/test";
import { buyerClaims, openLatestSubmission, sellerLogin, shootAllBeats, shot } from "./helpers";

/** P1 on the mock build: scenario extra_beat gives need_more_evidence after the first beats, then one extra beat. */
async function buyerToExtraInvite(page: Page) {
  await buyerClaims(page, "extra_beat", "Bình bị mẻ ở miệng bình.", { items: ["Bộ 6 chén men rạn"] });
  await shootAllBeats(page);
  await expect(page.getByText("Đang thẩm định, vui lòng chờ…")).toBeVisible();
  const intro = page.getByTestId("extra-intro");
  await expect(intro).toBeVisible({ timeout: 20_000 });
  await expect(intro).toContainText("Cần chụp thêm 1 nhịp cho Bộ 6 chén men rạn");
  await expect(intro.getByRole("timer")).toHaveText(/^(09:\d\d|10:00)$/);
}

test("P1 buyer: first beats → waiting → invited → extra beat → submitted", async ({ page }) => {
  await buyerToExtraInvite(page);
  await shot(page, "p1-buyer-extra-intro");
  await page.getByRole("button", { name: "Chụp thêm" }).click();
  await expect(page.getByText(/Chụp thêm 1\/1 · Lần 1\/2/)).toBeVisible();
  await expect(page.getByTestId("beat-items")).toContainText("Chụp thêm sản phẩm: Bộ 6 chén men rạn");
  await shot(page, "p1-buyer-extra-beat");
  await page.getByRole("button", { name: "Chụp", exact: true }).click();
  const done = page.getByRole("button", { name: "Hoàn tất" });
  await expect(done).toBeVisible({ timeout: 20_000 });
  await done.click();
  await expect(page).toHaveURL(/\/done$/);
  await expect(page.getByText("Đã gửi, người bán sẽ phản hồi")).toBeVisible();
  await expect(page.getByTestId("extra-invite")).toHaveCount(0);
  await expect(page.locator('input[type="file"]')).toHaveCount(0);
  await shot(page, "p1-buyer-done");
});

test("P1 seller: a request awaiting_extra shows the banner and can be decided at once", async ({ page }) => {
  await buyerToExtraInvite(page);
  await sellerLogin(page);
  await openLatestSubmission(page, "DH-7K2Q9M");
  await expect(page.getByTestId("awaiting-extra-banner")).toContainText("Đang chờ người mua chụp thêm");
  const card = page.locator('[data-testid^="item-card-"]').first();
  await expect(card.getByTestId("extra-beat-line")).toContainText("Đã mời chụp thêm để làm rõ: Vết hỏng nhất quán · Đang chờ");
  await expect(card.getByTestId("extra-cancel-note")).toBeVisible();
  await shot(page, "p1-seller-awaiting-extra");
  await card.getByRole("button", { name: "Hoàn tiền" }).click();
  await page.getByRole("button", { name: "Gửi quyết định cho 1 sản phẩm" }).click();
  // F5: every decision is confirmed first; it is sent by email and cannot be changed.
  await page.getByRole("dialog", { name: "Gửi quyết định?" }).getByRole("button", { name: "Gửi", exact: true }).click();
  await expect(card.getByTestId("decided")).toContainText("Hoàn tiền");
  await expect(page.getByTestId("awaiting-extra-banner")).toHaveCount(0);
  await expect(card.getByTestId("extra-beat-line")).toContainText("Đã hủy vì bạn đã quyết định");
  await shot(page, "p1-seller-decided");
});
