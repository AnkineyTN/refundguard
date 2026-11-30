import { expect, type Page } from "@playwright/test";

/** Buyer half of E-01 on the mock build with Chromium's fake camera: one or more lines, one complaint each. */
export async function buyerClaims(
  page: Page,
  scenario = "all_pass",
  complaint = "Một chiếc chén bị nứt chân.",
  { code = " dh-7k2q9m ", items = ["Bộ 6 chén men rạn"] }: { code?: string; items?: string[] } = {},
) {
  await page.goto(`/s/k7m4q2xa?reset=1&latency=fast&scenario=${scenario}`);
  await page.getByLabel("Mã đơn hàng").fill(code);
  await page.getByRole("button", { name: "Xác nhận" }).click();
  for (const [n, name] of items.entries()) {
    await page.getByRole("checkbox", { name, exact: true }).check();
    await page.getByLabel("Món này gặp vấn đề gì?").nth(n).fill(complaint);
  }
  await page.getByLabel("Họ tên").fill("Trần Văn Minh");
  await page.getByLabel("Email").fill("minh@example.com");
  await page.getByRole("checkbox", { name: /Tôi đồng ý/ }).check();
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

