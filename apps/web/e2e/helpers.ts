import { expect, type Page } from "@playwright/test";

/** Buyer half of E-01 on the mock build with Chromium's fake camera. */
export async function buyerClaims(page: Page, scenario = "all_pass", complaint = "Một chiếc chén bị nứt chân.") {
  await page.goto(`/s/k7m4q2xa?reset=1&latency=fast&scenario=${scenario}`);
  await page.getByLabel("Mã đơn hàng").fill(" dh-7k2q9m ");
  await page.getByRole("button", { name: "Tra mã đơn" }).click();
  await page.getByRole("radio", { name: "Bộ 6 chén men rạn" }).check();
  await page.getByRole("button", { name: "Đúng món này" }).click();
  await page.getByLabel("Họ tên").fill("Trần Văn Minh");
  await page.getByLabel("Số điện thoại").fill("+84 987 654 321");
  await page.getByLabel("Món hàng gặp vấn đề gì?").fill(complaint);
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Gửi yêu cầu" }).click();
}

export async function shootAllBeats(page: Page) {
  await page.getByRole("button", { name: /Bật camera/ }).click();
  for (;;) {
    await page.getByRole("button", { name: "Chụp", exact: true }).click();
    const next = page.getByRole("button", { name: /Chụp lại|Sang nhịp tiếp theo|Hoàn tất/ });
    await expect(next).toBeVisible({ timeout: 20_000 });
    const label = (await next.textContent()) ?? "";
    await next.click();
    if (label.includes("Hoàn tất")) break;
  }
}

