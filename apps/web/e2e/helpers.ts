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
    await page.getByLabel("Sản phẩm này gặp vấn đề gì?").nth(n).fill(complaint);
  }
  await fillBuyerAndSend(page);
}

/** Name, email, consent, then "Gửi yêu cầu": the bottom half of the buyer's claim form. */
export async function fillBuyerAndSend(page: Page) {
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

/** Logs in with the demo account (no reset: the mock keeps what the buyer just sent). */
export async function sellerLogin(page: Page, { reset = false }: { reset?: boolean } = {}) {
  await page.goto(reset ? "/seller/login?reset=1&latency=fast" : "/seller/login");
  await page.getByRole("button", { name: "Dùng tài khoản dùng thử" }).click();
  await expect(page).toHaveURL(/\/seller\/requests/);
}

/** Orders tab: a new order with one line, 3 Cốc gốm men lam (360.000 ₫). Returns its code. */
export async function createCupOrder(page: Page): Promise<string> {
  await page.getByRole("link", { name: "Đơn hàng", exact: true }).click();
  const form = page.getByTestId("order-form");
  const code = await form.getByLabel("Mã đơn").inputValue();
  expect(code).toMatch(/^DH-[A-Z0-9]{6}$/);
  await form.getByLabel("Sản phẩm dòng 1").selectOption({ label: "Cốc gốm men lam" });
  await form.getByLabel("Số lượng dòng 1", { exact: true }).fill("3");
  await expect(form.getByTestId("line-total")).toHaveText("360.000 ₫");
  await form.getByRole("button", { name: "Tạo đơn", exact: true }).click();
  await expect(page.getByTestId(`order-card-${code}`).getByTestId("order-line-row")).toContainText("Cốc gốm men lamSL: 3");
  return code;
}

/** In the requests tab: opens the order, then its latest submission (the verdict page). */
export async function openLatestSubmission(page: Page, orderCode: string) {
  const card = page.getByTestId(`inbox-order-${orderCode}`);
  await expect(card).toBeVisible();
  await card.getByRole("button", { name: `Đơn ${orderCode}` }).click();
  await card.locator('[data-testid^="submission-"]').first().click();
}

/** Screenshots land in test-results/screens, which the CI job uploads as an artifact on every run. */
export async function shot(page: Page, name: string) {
  await page.screenshot({ path: `test-results/screens/${name}.png`, fullPage: true });
}
