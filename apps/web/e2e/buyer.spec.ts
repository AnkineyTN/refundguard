import { expect, test } from "@playwright/test";
import { buyerClaims, shootAllBeats } from "./helpers";

test("E-01 buyer: order lookup → pick one line → 3 beats → submitted", async ({ page }) => {
  await buyerClaims(page);
  await expect(page.getByTestId("beat-instruction")).toHaveCount(0);
  await shootAllBeats(page);
  await expect(page.getByText("Đã gửi, người bán sẽ phản hồi")).toBeVisible();
  await expect(page.locator('input[type="file"]')).toHaveCount(0);
});

test("E-01 two lines of one order (one with quantity 2) → 4 beats, each naming its product", async ({ page }) => {
  await buyerClaims(page, "all_pass", "Sản phẩm bị nứt ở quai.", { code: "DH-CUP2X2", items: ["Cốc gốm men lam", "Tai nghe không dây"] });
  await page.getByRole("button", { name: /Bật camera/ }).click();
  await expect(page.getByText("Nhịp 1/4", { exact: false })).toBeVisible();
  await expect(page.getByTestId("beat-items")).toContainText("Cốc gốm men lam, Tai nghe không dây");
  for (;;) {
    await page.getByRole("button", { name: "Chụp", exact: true }).click();
    const next = page.getByRole("button", { name: /Sang nhịp tiếp theo|Hoàn tất/ });
    await expect(next).toBeVisible({ timeout: 20_000 });
    const label = (await next.textContent()) ?? "";
    await next.click();
    if (label.includes("Hoàn tất")) break;
  }
  await expect(page.getByText("Đã gửi, người bán sẽ phản hồi")).toBeVisible();
});
