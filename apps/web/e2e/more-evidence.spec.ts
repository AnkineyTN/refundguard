import { expect, test } from "@playwright/test";
import { buyerClaims, fillBuyerAndSend, openLatestSubmission, sellerLogin, shootAllBeats, shot } from "./helpers";

/**
 * C2h (docs/14-ui-more-evidence.md) on the mock build: "Yêu cầu thêm bằng chứng" opens that product again, so the buyer
 * looks the order code up again, picks it and sends a new request, and the seller sees the second submission.
 */
test("more evidence: seller asks → buyer sends the product again → the order shows two submissions", async ({ page }) => {
  // 1. The buyer's first request, fully shot.
  await buyerClaims(page, "all_pass", "Một chiếc chén bị nứt chân.");
  await shootAllBeats(page);
  await expect(page.getByText("Đã gửi, người bán sẽ phản hồi")).toBeVisible();

  // 2. The seller asks for more evidence on that product.
  await sellerLogin(page);
  await openLatestSubmission(page, "DH-7K2Q9M");
  const card = page.locator('[data-testid^="item-card-"]').first();
  await expect(card.getByTestId("label-badge")).toBeVisible({ timeout: 15_000 });
  await card.getByRole("button", { name: "Yêu cầu thêm bằng chứng" }).click();
  await expect(card.getByTestId("reopen-note")).toHaveText("Sản phẩm này sẽ được mở lại để người mua gửi yêu cầu mới và chụp lại.");
  await shot(page, "c2h-seller-choose");
  await page.getByRole("button", { name: "Gửi quyết định cho 1 sản phẩm" }).click();
  // F5: every decision is confirmed first; it is sent by email and cannot be changed.
  await page.getByRole("dialog", { name: "Gửi quyết định?" }).getByRole("button", { name: "Gửi", exact: true }).click();
  await expect(card.getByTestId("decided")).toContainText("Yêu cầu thêm bằng chứng");
  await expect(card.getByTestId("reopened-note")).toHaveText("Người mua đã gửi lại được sản phẩm này. Email gửi người mua có kèm link shop.");
  await expect(card.getByTestId(/^email-status-/)).toContainText("Đã gửi email");
  await shot(page, "c2h-seller-decided");

  // 3. The buyer looks the same order up again and can pick the product (no reset: the mock keeps its data).
  await page.goto("/s/k7m4q2xa?latency=fast&scenario=all_pass");
  await page.getByLabel("Mã đơn hàng").fill("DH-7K2Q9M");
  await page.getByRole("button", { name: "Xác nhận" }).click();
  const box = page.getByRole("checkbox", { name: "Bộ 6 chén men rạn", exact: true });
  await expect(box).toBeEnabled();
  await expect(page.getByText("Sản phẩm này đã gửi yêu cầu")).toHaveCount(0);
  await box.check();
  await page.getByLabel("Sản phẩm này gặp vấn đề gì?").fill("Chén vẫn nứt, đây là ảnh chụp lại.");
  await fillBuyerAndSend(page);
  await expect(page).toHaveURL(/\/capture$/);

  // 4. The seller sees two submissions of the order, newest first.
  await sellerLogin(page);
  const order = page.getByTestId("inbox-order-DH-7K2Q9M");
  await order.getByRole("button", { name: "Đơn DH-7K2Q9M" }).click();
  const submissions = order.locator('[data-testid^="submission-"]');
  await expect(submissions).toHaveCount(2);
  await expect(submissions.first()).toContainText("Bộ 6 chén men rạn");
  await expect(submissions.nth(1)).toContainText("Bộ 6 chén men rạn");
  await shot(page, "c2h-two-submissions");
});
