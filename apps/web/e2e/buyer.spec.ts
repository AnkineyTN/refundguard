import { expect, test } from "@playwright/test";
import { buyerClaims, shootAllBeats } from "./helpers";

test("E-01 buyer: order lookup → pick product → 3 beats → submitted", async ({ page }) => {
  await buyerClaims(page);
  await expect(page.getByTestId("beat-instruction")).toHaveCount(0);
  await shootAllBeats(page);
  await expect(page.getByText("Đã gửi, người bán sẽ phản hồi")).toBeVisible();
  await expect(page.locator('input[type="file"]')).toHaveCount(0);
});
