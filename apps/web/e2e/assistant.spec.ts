import { expect, test } from "@playwright/test";
import { sellerLogin, shot } from "./helpers";

/** The seller's assistant (docs/13-ui-assistant.md) on the mock build: ask, read the answer, open the cited request. */
const SAMPLE = "01KB30B4C6D8E0F2G4H6J8K0M2";

test.describe("wide screen: the chat is a column beside the inbox", () => {
  // The project emulates a phone (Pixel 7); a desktop width needs a desktop browser, or the chat stays a drawer.
  test.use({ viewport: { width: 1440, height: 900 }, isMobile: false, hasTouch: false });

  test("ask a question, click the cited request and land on its verdict page", async ({ page }) => {
    await sellerLogin(page, { reset: true });
    const chat = page.getByTestId("assistant-column");
    await expect(chat.getByText("Trợ lý chỉ đọc dữ liệu, không quyết định thay bạn.")).toBeVisible();
    await expect(page.getByRole("button", { name: "Hỏi trợ lý" })).toHaveCount(0);
    await shot(page, "assistant-empty");

    await chat.getByRole("button", { name: "Hồ sơ nào cần xem trước hôm nay?" }).click();
    await expect(chat.getByLabel("Câu hỏi cho trợ lý")).toHaveValue("Hồ sơ nào cần xem trước hôm nay?");
    await chat.getByRole("button", { name: "Gửi câu hỏi" }).click();

    const reply = chat.getByTestId("assistant-reply");
    await expect(reply).toBeVisible({ timeout: 15_000 });
    await expect(reply.getByTestId("assistant-steps")).toContainText("Đã xem");
    await shot(page, "assistant-answer");

    await reply.getByTestId("assistant-cited").getByRole("link").click();
    await expect(page).toHaveURL(new RegExp(`/seller/requests/${SAMPLE}$`));
    await expect(page.getByText("DH-TRIAL2").first()).toBeVisible();
    // The conversation is still there on the verdict page.
    await expect(page.getByTestId("assistant-column").getByTestId("assistant-reply")).toBeVisible();
    // Nothing in the chat decides or messages the buyer.
    await expect(page.getByTestId("assistant-column").getByRole("button", { name: /Hoàn tiền|Từ chối|Gửi quyết định/ })).toHaveCount(0);
    await shot(page, "assistant-on-verdict");
  });

  test("no chat on the other tabs", async ({ page }) => {
    await sellerLogin(page, { reset: true });
    await page.getByRole("link", { name: "Đơn hàng", exact: true }).click();
    await expect(page).toHaveURL(/\/seller\/orders/);
    await expect(page.getByTestId("assistant-column")).toHaveCount(0);
    await expect(page.getByLabel("Câu hỏi cho trợ lý")).toHaveCount(0);
  });
});

test.describe("phone: a button opens the chat as a drawer", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("open the drawer, ask, and read the answer", async ({ page }) => {
    await sellerLogin(page, { reset: true });
    await page.getByRole("button", { name: "Hỏi trợ lý" }).click();
    const dialog = page.getByRole("dialog", { name: "Trợ lý" });
    await expect(dialog).toBeVisible();
    await dialog.getByLabel("Câu hỏi cho trợ lý").fill("Tuần này có bao nhiêu hồ sơ cần thêm bằng chứng?");
    await dialog.getByRole("button", { name: "Gửi câu hỏi" }).click();
    await expect(dialog.getByTestId("assistant-reply")).toBeVisible({ timeout: 15_000 });
    await expect(dialog.getByTestId("assistant-answer")).toContainText("7 ngày qua");
    await shot(page, "assistant-phone");
    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);
  });
});
