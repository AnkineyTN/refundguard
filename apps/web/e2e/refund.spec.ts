import { expect, test } from "@playwright/test";
import { createCupOrder, fillBuyerAndSend, sellerLogin, shot } from "./helpers";

/**
 * W04 (docs/11-ui-changes.md §3–4): the seller sells 3 Cốc gốm men lam, the buyer claims that line with one photo
 * session, and the seller finds the order in "Yêu cầu hoàn hàng", opens its submission and reads the assessment.
 */
test("W04 flow: order with quantity 3 → buyer picks it and shoots one unit → seller opens it from the requests tab", async ({ page }) => {
  await sellerLogin(page, { reset: true });
  const code = await createCupOrder(page);

  // Buyer: the product with its quantity, the one-photo note, then the capture screen.
  await page.goto("/s/k7m4q2xa?latency=fast&scenario=all_pass");
  await page.getByLabel("Mã đơn hàng").fill(code);
  await page.getByRole("button", { name: "Xác nhận" }).click();
  await expect(page.getByText("Cốc gốm men lam", { exact: true })).toBeVisible();
  await expect(page.getByTestId("quantity-tag")).toHaveText("SL: 3");
  await expect(page.getByTestId("item-refund-i1")).toHaveText("360.000 ₫");
  await page.getByRole("checkbox", { name: "Cốc gốm men lam", exact: true }).check();
  await expect(page.getByTestId("quantity-note-i1")).toHaveText("Bạn chỉ cần chụp 1 chiếc bị lỗi. Nếu được chấp nhận, cả 3 chiếc Cốc gốm men lam sẽ được hoàn.");
  await page.getByLabel("Sản phẩm này gặp vấn đề gì?").fill("Một chiếc cốc bị nứt ở quai.");
  await shot(page, "buyer-picker");
  await fillBuyerAndSend(page);

  await expect(page.getByTestId("claimed-items")).toContainText("Cốc gốm men lam x3");
  await expect(page.getByTestId("one-unit-note")).toHaveText("Mỗi sản phẩm chỉ cần chụp một chiếc.");
  await expect(page.locator('input[type="file"]')).toHaveCount(0);
  await page.getByRole("button", { name: /Bật camera/ }).click();

  // Beat 1 (overview) has no reminder; beat 2 (closeup) reminds to photograph one unit.
  await expect(page.getByText("Nhịp 1/3")).toBeVisible();
  await expect(page.getByTestId("beat-reminder")).toHaveCount(0);
  await page.getByRole("button", { name: "Chụp", exact: true }).click();
  await page.getByRole("button", { name: "Sang nhịp tiếp theo" }).click({ timeout: 20_000 });
  await expect(page.getByText("Nhịp 2/3")).toBeVisible();
  await expect(page.getByTestId("beat-reminder")).toHaveText("Chụp 1 chiếc Cốc gốm men lam bị lỗi");
  for (;;) {
    await page.getByRole("button", { name: "Chụp", exact: true }).click();
    const next = page.getByRole("button", { name: /Sang nhịp tiếp theo|Hoàn tất/ });
    await expect(next).toBeVisible({ timeout: 20_000 });
    const label = (await next.textContent()) ?? "";
    await next.click();
    if (label.includes("Hoàn tất")) break;
  }
  await expect(page.getByText("Đã gửi, người bán sẽ phản hồi")).toBeVisible();
  await expect(page.getByTestId("claimed-items")).toContainText("Sản phẩm đã gửi: Cốc gốm men lam x3");

  // Seller: only orders that had a request are listed; the order opens to its submissions.
  await sellerLogin(page);
  const card = page.getByTestId(`inbox-order-${code}`);
  await expect(card).toBeVisible();
  await expect(page.getByTestId("inbox-order-DH-3P8XWA")).toHaveCount(0);
  await expect(page.getByTestId("inbox-order-DH-7K2Q9M")).toHaveCount(0);
  await expect(page.getByTestId("inbox-order-DH-TRIAL2")).toBeVisible();
  await card.getByRole("button", { name: `Đơn ${code}` }).click();
  const submission = card.locator('[data-testid^="submission-"]');
  await expect(submission).toHaveCount(1);
  await expect(submission).toContainText("Cốc gốm men lam");
  await expect(submission.getByTestId("quantity-tag")).toHaveText("SL: 3");
  await shot(page, "seller-requests");

  // The submission opens the assessment: value of the whole line, label, signals.
  await submission.click();
  const item = page.getByTestId("item-card-i1");
  await expect(item.getByRole("heading", { name: /Cốc gốm men lam/ })).toBeVisible();
  await expect(item.getByTestId("refund-value")).toHaveText("Số lượng: 3 · Giá trị hoàn: 360.000 ₫ (120.000 ₫ / chiếc)");
  await expect(item.getByTestId("label-badge")).toContainText("Đáng tin", { timeout: 15_000 });
  await expect(item.getByTestId("signal-challenge_compliance")).toBeVisible();
  await shot(page, "seller-verdict");

  // Back to the list: the same order is still open and its line carries the refund note.
  await page.getByRole("link", { name: "← Hộp yêu cầu" }).click();
  await expect(page).toHaveURL(new RegExp(`/seller/requests\\?order=${code}$`));
  await expect(card.locator('[data-testid^="submission-"]')).toHaveCount(1);
  await expect(card.getByTestId("order-line-row")).toContainText("Đáng tin", { timeout: 10_000 });

  // The orders tab has no refund note and the order is locked.
  await page.getByRole("link", { name: "Đơn hàng", exact: true }).click();
  const orderCard = page.getByTestId(`order-card-${code}`);
  await expect(orderCard.getByTestId("order-line-row")).toContainText("Cốc gốm men lamSL: 3");
  await expect(orderCard).not.toContainText(/Đáng tin|Nghi giả|Cần thêm bằng chứng|Đã có kết luận|Đang thẩm định|Chưa có yêu cầu/);
  await expect(orderCard.getByRole("button", { name: "Sửa", exact: true })).toBeDisabled();
  await expect(orderCard.getByRole("button", { name: "Xóa", exact: true })).toBeDisabled();
  await expect(orderCard).toContainText("Đơn đã có yêu cầu hoàn hàng nên không sửa hay xóa được.");
});
