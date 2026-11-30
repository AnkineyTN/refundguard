import { expect, test } from "@playwright/test";
import { buyerClaims, shootAllBeats } from "./helpers";

test("E-01 buyer: order lookup → pick one line → 3 beats → submitted", async ({ page }) => {
  await buyerClaims(page);
  await expect(page.getByTestId("beat-instruction")).toHaveCount(0);
  await shootAllBeats(page);
  await expect(page.getByText("Đã gửi, người bán sẽ phản hồi")).toBeVisible();
  await expect(page.locator('input[type="file"]')).toHaveCount(0);
});

test("E-01 two units of one product → 4 beats, each naming its unit", async ({ page }) => {
  await buyerClaims(page, "all_pass", "Cốc bị nứt ở quai.", { code: "DH-CUP2X2", items: ["Cốc gốm men lam (1/2)", "Cốc gốm men lam (2/2)"] });
  await page.getByRole("button", { name: /Bật camera/ }).click();
  await expect(page.getByText("Nhịp 1/4", { exact: false })).toBeVisible();
  await expect(page.getByTestId("beat-items")).toContainText("Cốc gốm men lam (món 1/2), Cốc gốm men lam (món 2/2)");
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
