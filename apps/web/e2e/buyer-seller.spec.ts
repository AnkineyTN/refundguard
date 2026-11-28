import { expect, test, type Page } from "@playwright/test";

async function createRequest(page: Page, query: string) {
  await page.goto(`/s/demo-shop?reset=1&latency=fast${query}`);
  await page.getByLabel("Mã đơn hàng").fill("DEMO-001");
  await page.getByLabel("Email").fill("a@gmail.com");
  await page.getByRole("radio", { name: /Cốc sứ trắng/ }).click();
  await page.getByLabel("Mô tả").fill("Cốc bị nứt ở quai khi mở hộp.");
  await page.getByRole("button", { name: "Tạo hồ sơ" }).click();
  await expect(page.getByTestId("buyer-status")).toHaveText("Đang chờ bạn chụp ảnh");
  return page.url().split("/r/")[1]!;
}

async function captureAll(page: Page) {
  await page.getByRole("link", { name: "Bắt đầu chụp" }).click();
  await page.getByRole("button", { name: "Bắt đầu chụp" }).click();
  for (let i = 0; i < 8; i++) {
    const shoot = page.getByRole("button", { name: "Chụp", exact: true });
    await expect(shoot).toBeEnabled();
    await shoot.click();
    await expect(page.getByTestId("frame-outcome")).toBeVisible();
    const next = page.getByRole("button", { name: /Sang nhịp tiếp theo|Chụp lại|Hoàn tất/ });
    const done = (await next.textContent()) === "Hoàn tất";
    await next.click();
    if (done) return;
  }
  throw new Error("challenge did not complete");
}

test("E-01: valid claim → 4 steps → seller sees Gợi ý chấp nhận and accepts", async ({ page }) => {
  const code = await createRequest(page, "&scenario=all_pass");
  await captureAll(page);
  await expect(page.getByTestId("buyer-status")).toHaveText("Đã gửi, shop đang xem xét");

  await page.goto("/seller/login");
  await page.getByRole("button", { name: "Đăng nhập tài khoản demo" }).click();
  const row = page.getByTestId("request-row").filter({ hasText: code });
  // The verdict materializes 2–3 s after submission (fast latency); reload the queue until it shows.
  await expect(async () => {
    await page.goto("/seller/requests?status=awaiting_review");
    await expect(row.getByTestId("label-badge")).toContainText("Gợi ý chấp nhận", { timeout: 2_000 });
  }).toPass({ timeout: 20_000 });

  await row.click();
  await expect(page.getByTestId("signal-step_compliance")).toBeVisible();
  await page.getByRole("button", { name: "Chấp nhận" }).click();
  await page.getByRole("button", { name: "Xác nhận: Chấp nhận" }).click();
  await expect(page.getByText("Đã quyết định: Đã chấp nhận.")).toBeVisible();

  await page.goto(`/r/${code}`);
  await expect(page.getByTestId("buyer-status")).toHaveText("Shop đã chấp nhận yêu cầu");
});

// TODO(E-02): ?scenario=wrong_code_twice → step 0 fails twice, flow continues, seller sees code_step_failed and not "Gợi ý chấp nhận".
test.fixme("E-02: wrong code twice", async () => {});
// TODO(E-03): ?scenario=late_frame → step 1 shows "Quá hạn", attempt 2 has a different instruction.
test.fixme("E-03: late frame", async () => {});
// TODO(E-12): separate project without fake-device args; stub enumerateDevices → [] and expect the W-16 QR on /s/demo-shop.
test.fixme("E-12: no camera handoff", async () => {});
