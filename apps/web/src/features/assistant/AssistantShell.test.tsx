import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import SellerLayout from "@/features/seller/SellerLayout";
import { sellerHandlers } from "@/mocks/handlers/seller";
import { clearJar, setSellerCookie } from "@/mocks/jar";
import { resetStore, updateSettings } from "@/mocks/store";
import { renderRoutes } from "@/test/render";
import AssistantShell from "./AssistantShell";

const server = setupServer(...sellerHandlers);
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
beforeEach(() => {
  resetStore();
  clearJar();
  updateSettings({ latency: "fast", scenario: "all_pass" });
  setSellerCookie({ shop_id: "k7m4q2xa" });
});
afterEach(() => {
  server.resetHandlers();
  vi.unstubAllGlobals();
});
afterAll(() => server.close());

/** The seller console as the router builds it: the chat shell wraps the two request pages only. */
const renderConsole = (path = "/seller/requests") =>
  renderRoutes(
    [
      { path: "/seller/login", element: <p>trang đăng nhập</p> },
      {
        path: "/seller",
        element: <SellerLayout />,
        children: [
          {
            element: <AssistantShell />,
            children: [
              { path: "requests", element: <p>hộp yêu cầu</p> },
              { path: "requests/:id", element: <p>trang kết luận</p> },
            ],
          },
          { path: "orders", element: <p>đơn hàng</p> },
          { path: "link", element: <p>link shop</p> },
        ],
      },
    ],
    path,
  );

/** A wide screen (the chat is a column on the right). */
const wideScreen = () =>
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: true, media: query, addEventListener: () => {}, removeEventListener: () => {} }));

const openButton = () => screen.getByRole("button", { name: "Hỏi trợ lý" });
const box = () => screen.getByLabelText("Câu hỏi cho trợ lý");
async function ask(text: string) {
  await userEvent.type(box(), text);
  await userEvent.click(screen.getByRole("button", { name: "Gửi câu hỏi" }));
}

describe("narrow screen: a button opens the chat as a drawer", () => {
  it("shows 'Hỏi trợ lý' on the inbox and the verdict page, not on the other tabs", async () => {
    const { router } = renderConsole();
    expect(await screen.findByText("hộp yêu cầu")).toBeInTheDocument();
    expect(openButton()).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await router.navigate("/seller/requests/01KB30B4C6D8E0F2G4H6J8K0M2");
    expect(await screen.findByText("trang kết luận")).toBeInTheDocument();
    expect(openButton()).toBeInTheDocument();

    for (const path of ["/seller/orders", "/seller/link"]) {
      await router.navigate(path);
      await waitFor(() => expect(screen.queryByRole("button", { name: "Hỏi trợ lý" })).not.toBeInTheDocument());
      expect(screen.queryByLabelText("Câu hỏi cho trợ lý")).not.toBeInTheDocument();
    }
  });

  it("opens a dialog with the chat; Esc, the close button and a click outside close it", async () => {
    renderConsole();
    await screen.findByText("hộp yêu cầu");
    await userEvent.click(openButton());
    const dialog = screen.getByRole("dialog", { name: "Trợ lý" });
    expect(within(dialog).getByText("Trợ lý chỉ đọc dữ liệu, không quyết định thay bạn.")).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await userEvent.click(openButton());
    await userEvent.click(screen.getByRole("button", { name: "Đóng trợ lý" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await userEvent.click(openButton());
    await userEvent.click(screen.getByTestId("assistant-backdrop"));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("the button is a row that sticks under the page header, never floating over the page's own bars; the drawer sits directly under <body>", async () => {
    renderConsole();
    await screen.findByText("hộp yêu cầu");
    // A floating (fixed) button covered the verdict page's sticky "Gửi quyết định" bar and the mock banner.
    const bar = screen.getByTestId("assistant-bar");
    expect(openButton().parentElement).toBe(bar);
    expect(bar.className).toMatch(/\bsticky\b/);
    expect(bar.className).toContain("top-[var(--header-h)]"); // right under the sticky header (z-30), above the page (z-20)
    expect(bar.className).not.toMatch(/\bfixed\b|\babsolute\b/);
    expect(openButton().className).not.toMatch(/\bfixed\b|\babsolute\b/);
    expect(bar.parentElement).toBe(screen.getByText("hộp yêu cầu").parentElement);
    await userEvent.click(openButton());
    const backdrop = screen.getByTestId("assistant-backdrop");
    expect(backdrop.parentElement).toBe(document.body);
    expect(backdrop.className).toContain("z-[60]"); // above the sticky header (z-30) and the mock banner (z-40)
    expect(screen.getByRole("button", { name: "Đóng trợ lý" })).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Đóng trợ lý" }));
    expect(openButton().parentElement).toBe(bar);
  });

  it("keeps the conversation across the inbox, the verdict page and the other tabs", async () => {
    const { router } = renderConsole();
    await screen.findByText("hộp yêu cầu");
    await userEvent.click(openButton());
    await ask("Hồ sơ mới nhất?");
    await screen.findByTestId("assistant-reply");
    await userEvent.click(screen.getByRole("button", { name: "Đóng trợ lý" }));

    await router.navigate("/seller/requests/01KB30B4C6D8E0F2G4H6J8K0M2");
    await userEvent.click(await screen.findByRole("button", { name: "Hỏi trợ lý" }));
    expect(screen.getByText("Hồ sơ mới nhất?")).toBeInTheDocument();
    expect(screen.getByTestId("assistant-reply")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Đóng trợ lý" }));

    await router.navigate("/seller/orders");
    await screen.findByText("đơn hàng");
    await router.navigate("/seller/requests");
    await userEvent.click(await screen.findByRole("button", { name: "Hỏi trợ lý" }));
    expect(screen.getByText("Hồ sơ mới nhất?")).toBeInTheDocument();
    expect(screen.queryByTestId("assistant-suggestions")).not.toBeInTheDocument();
  });

  it("a click on a cited id (chip or id in the answer) opens that verdict page and closes the drawer, so the page shows", async () => {
    const { router } = renderConsole();
    await screen.findByText("hộp yêu cầu");
    await userEvent.click(openButton());
    await ask("Hồ sơ nào cần xem trước?");
    await userEvent.click(within(await screen.findByTestId("assistant-cited")).getByRole("link"));
    expect(router.state.location.pathname).toBe("/seller/requests/01KB30B4C6D8E0F2G4H6J8K0M2");
    expect(await screen.findByText("trang kết luận")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.queryByTestId("assistant-backdrop")).not.toBeInTheDocument();

    // The same for the id written inside the answer, and the conversation is still there on reopening.
    await router.navigate("/seller/requests");
    await userEvent.click(await screen.findByRole("button", { name: "Hỏi trợ lý" }));
    expect(screen.getByTestId("assistant-reply")).toBeInTheDocument();
    await userEvent.click(within(screen.getByTestId("assistant-answer")).getAllByRole("link")[0]!);
    expect(router.state.location.pathname).toMatch(/^\/seller\/requests\/01KB/);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Hỏi trợ lý" }));
    expect(screen.getByText("Hồ sơ nào cần xem trước?")).toBeInTheDocument();
  });

  it("a click that is not a plain one (Ctrl/Cmd, Shift) and a click on text leave the drawer open", async () => {
    const user = userEvent.setup(); // one session, so the held key counts for the click that follows
    renderConsole();
    await screen.findByText("hộp yêu cầu");
    await user.click(openButton());
    await user.type(box(), "Hồ sơ nào cần xem trước?");
    await user.click(screen.getByRole("button", { name: "Gửi câu hỏi" }));
    const chip = within(await screen.findByTestId("assistant-cited")).getByRole("link");
    for (const key of ["Control", "Meta", "Shift"]) {
      await user.keyboard(`{${key}>}`);
      await user.click(chip);
      await user.keyboard(`{/${key}}`);
      expect(screen.getByRole("dialog")).toBeInTheDocument();
    }
    await user.click(screen.getByTestId("assistant-answer"));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });
});

describe("wide screen: the chat is a column on the right", () => {
  it("shows the chat beside the page, no button, and can fold it", async () => {
    wideScreen();
    renderConsole();
    await screen.findByText("hộp yêu cầu");
    const column = screen.getByTestId("assistant-column");
    expect(within(column).getByLabelText("Câu hỏi cho trợ lý")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Hỏi trợ lý" })).not.toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Thu gọn trợ lý" }));
    expect(screen.queryByLabelText("Câu hỏi cho trợ lý")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Mở trợ lý" }));
    expect(screen.getByLabelText("Câu hỏi cho trợ lý")).toBeInTheDocument();
  });

  it("is not on the Đơn hàng tab", async () => {
    wideScreen();
    renderConsole("/seller/orders");
    await screen.findByText("đơn hàng");
    expect(screen.queryByTestId("assistant-column")).not.toBeInTheDocument();
  });

  it("the chat is one place only: no second copy in the page", async () => {
    wideScreen();
    renderConsole();
    await screen.findByText("hộp yêu cầu");
    expect(screen.getAllByLabelText("Câu hỏi cho trợ lý")).toHaveLength(1);
  });
});

describe("401 while asking", () => {
  it("sends the seller back to the login page, like any other seller page", async () => {
    wideScreen();
    const { router } = renderConsole();
    await screen.findByText("hộp yêu cầu");
    clearJar(); // the session ended meanwhile
    await ask("Còn đó không?");
    await waitFor(() => expect(router.state.location.pathname).toBe("/seller/login"));
    expect(await screen.findByText("trang đăng nhập")).toBeInTheDocument();
  });
});
