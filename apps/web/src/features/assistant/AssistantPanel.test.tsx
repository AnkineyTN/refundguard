import type { AssistantReply, AssistantRequest } from "@refundguard/contracts/types";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { sellerHandlers } from "@/mocks/handlers/seller";
import { clearJar, setSellerCookie } from "@/mocks/jar";
import { getState, resetStore, updateSettings } from "@/mocks/store";
import { renderRoutes } from "@/test/render";
import { AssistantPanel, SUGGESTIONS } from "./AssistantPanel";
import { AssistantProvider } from "./AssistantProvider";

const SAMPLE = "01KB30B4C6D8E0F2G4H6J8K0M2";

const server = setupServer(...sellerHandlers);
let bodies: AssistantRequest[] = [];
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
beforeEach(() => {
  resetStore();
  clearJar();
  bodies = [];
  updateSettings({ latency: "fast", scenario: "all_pass" });
  setSellerCookie({ shop_id: "k7m4q2xa" });
  server.events.on("request:start", async ({ request }) => {
    if (request.url.endsWith("/api/seller/assistant")) bodies.push((await request.clone().json()) as AssistantRequest);
  });
});
afterEach(() => {
  server.events.removeAllListeners();
  server.resetHandlers();
  vi.restoreAllMocks();
});
afterAll(() => server.close());

const renderChat = () =>
  renderRoutes(
    [
      {
        path: "/seller/requests",
        element: (
          <AssistantProvider>
            <AssistantPanel />
          </AssistantProvider>
        ),
      },
      { path: "/seller/requests/:id", element: <p>trang kết luận</p> },
    ],
    "/seller/requests",
  );

const box = () => screen.getByLabelText("Câu hỏi cho trợ lý");
const sendButton = () => screen.getByRole("button", { name: "Gửi câu hỏi" });
async function ask(text: string) {
  await userEvent.type(box(), text);
  await userEvent.click(sendButton());
}
const reply = (over: Partial<AssistantReply> = {}): AssistantReply => ({ answer_vi: "Đây là câu trả lời.", cited_request_ids: [], drafts: [], steps: [], messages_left_today: 29, ...over });
const answerWith = (r: AssistantReply) => http.post("*/api/seller/assistant", () => HttpResponse.json(r));
const failWith = (status: number, code: string, message_vi: string) =>
  http.post("*/api/seller/assistant", () => HttpResponse.json({ error: { code, message_vi, details: {} } }, { status }));

describe("the empty chat", () => {
  it("says it only reads, offers 3 suggestions that fill the box without sending", async () => {
    renderChat();
    expect(screen.getByText("Trợ lý chỉ đọc dữ liệu, không quyết định thay bạn.")).toBeInTheDocument();
    expect(box()).toHaveAttribute("placeholder", "Hỏi về các yêu cầu hoàn hàng của shop…");
    const suggestions = within(screen.getByTestId("assistant-suggestions")).getAllByRole("button");
    expect(suggestions.map((b) => b.textContent)).toEqual([...SUGGESTIONS]);
    await userEvent.click(suggestions[1]!);
    expect(box()).toHaveValue("Vì sao hồ sơ mới nhất bị nghi giả?");
    expect(bodies).toEqual([]);
    expect(sendButton()).toBeEnabled();
  });
});

describe("asking", () => {
  it("shows what the assistant did, the answer with its id as a link, the chips and the stored draft with a working copy button", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    const { router } = renderChat();
    await ask("Soạn tin từ chối cho yêu cầu đó.");

    const answer = await screen.findByTestId("assistant-answer");
    expect(answer).toHaveTextContent(`mã yêu cầu ${SAMPLE}`);
    expect(within(answer).getByRole("link", { name: SAMPLE })).toHaveAttribute("href", `/seller/requests/${SAMPLE}`);
    expect(screen.getByText("Soạn tin từ chối cho yêu cầu đó.")).toBeInTheDocument(); // the question's bubble
    const steps = screen.getByTestId("assistant-steps");
    expect(steps).toHaveTextContent(/Đã xem \d+ mục/);
    const cited = screen.getByTestId("assistant-cited");
    expect(cited).toHaveTextContent("Yêu cầu được dẫn");
    expect(within(cited).getByRole("link")).toHaveTextContent("…H6J8K0M2");

    const drafts = screen.getByTestId("assistant-drafts");
    expect(drafts).toHaveTextContent("Hệ thống tự gửi email khi bạn gửi quyết định; tin dưới đây chỉ để tham khảo.");
    expect(drafts).toHaveTextContent("Từ chối · yêu cầu …H6J8K0M2 · sản phẩm i1");
    const text = getState().requests[SAMPLE]!.items[0]!.verdict!.reply_drafts.reject;
    expect(drafts).toHaveTextContent(text);
    await userEvent.click(within(drafts).getByRole("button", { name: "Sao chép" }));
    expect(writeText).toHaveBeenCalledWith(text);

    // Read-only: nothing here decides, changes a label or messages the buyer.
    for (const name of [/Hoàn tiền/, /Từ chối/, /Yêu cầu thêm bằng chứng/, /Gửi quyết định/, /Gửi tin/]) expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();

    await userEvent.click(within(cited).getByRole("link"));
    expect(router.state.location.pathname).toBe(`/seller/requests/${SAMPLE}`);
    expect(screen.getByText("trang kết luận")).toBeInTheDocument();
  });

  it("steps open on a click and say what was done", async () => {
    renderChat();
    await ask("Hồ sơ mới nhất?");
    const steps = await screen.findByTestId("assistant-steps");
    await userEvent.click(within(steps).getByText(/Đã xem \d+ mục/));
    expect(steps).toHaveTextContent(/Xem \d+ yêu cầu/);
  });

  it("no steps, no cited ids, no drafts: only the answer shows", async () => {
    server.use(answerWith(reply()));
    renderChat();
    await ask("Chào");
    expect(await screen.findByText("Đây là câu trả lời.")).toBeInTheDocument();
    for (const id of ["assistant-steps", "assistant-cited", "assistant-drafts"]) expect(screen.queryByTestId(id)).not.toBeInTheDocument();
    expect(screen.queryByTestId("assistant-suggestions")).not.toBeInTheDocument();
    expect(box()).toHaveValue("");
  });

  it("answer text is shown as text: tags and scripts do not run, Markdown stays as typed", async () => {
    server.use(answerWith(reply({ answer_vi: '<script>window.__pwned = 1</script> <img src=x onerror="window.__pwned = 2"> **đậm** [x](javascript:alert(1))' })));
    const { container } = renderChat();
    await ask("Thử");
    const answer = await screen.findByTestId("assistant-answer");
    expect(answer.textContent).toContain("<script>window.__pwned = 1</script>");
    expect(answer.textContent).toContain("**đậm**");
    expect(container.querySelector("script, img, b, strong")).toBeNull();
    expect(answer.querySelector("a")).toBeNull();
    expect((window as unknown as { __pwned?: number }).__pwned).toBeUndefined();
  });

  it("keeps the line breaks of the answer", async () => {
    server.use(answerWith(reply({ answer_vi: "Dòng một\nDòng hai" })));
    renderChat();
    await ask("Thử");
    expect((await screen.findByTestId("assistant-answer")).className).toContain("whitespace-pre-wrap");
  });
});

describe("what is sent", () => {
  it("trims the question; Enter sends, Shift+Enter breaks the line", async () => {
    server.use(answerWith(reply()));
    renderChat();
    await userEvent.type(box(), "  một{Shift>}{Enter}{/Shift}hai  ");
    expect(box()).toHaveValue("  một\nhai  ");
    expect(bodies).toEqual([]);
    await userEvent.type(box(), "{Enter}");
    await screen.findByText("Đây là câu trả lời.");
    expect(bodies).toEqual([{ message: "một\nhai", history: [] }]);
  });

  it("an empty or blank question is not sent; one over 500 characters is not sent and shows the counter", async () => {
    renderChat();
    expect(sendButton()).toBeDisabled();
    await userEvent.type(box(), "   ");
    expect(sendButton()).toBeDisabled();
    await userEvent.type(box(), "{Enter}");
    fireEvent.change(box(), { target: { value: "a".repeat(500) } });
    expect(sendButton()).toBeEnabled();
    expect(screen.getByTestId("assistant-counter")).toHaveTextContent("500/500");
    fireEvent.change(box(), { target: { value: "a".repeat(501) } });
    expect(sendButton()).toBeDisabled();
    expect(screen.getByTestId("assistant-counter")).toHaveTextContent("501/500");
    await userEvent.type(box(), "{Enter}");
    expect(bodies).toEqual([]);
    fireEvent.change(box(), { target: { value: "a".repeat(399) } });
    expect(screen.queryByTestId("assistant-counter")).not.toBeInTheDocument();
  });

  it("sends the last 10 turns as history, oldest first; the fixed sentence of a 200 reply counts, a failed question does not", async () => {
    const fixed = "Trợ lý chưa trả lời kịp, bạn thử hỏi ngắn hơn.";
    let n = 0;
    server.use(
      http.post("*/api/seller/assistant", () => {
        n++;
        if (n === 2) return HttpResponse.json({ error: { code: "ai_unavailable", message_vi: "Hệ thống đang bận.", details: {} } }, { status: 502 });
        return HttpResponse.json(reply({ answer_vi: n === 1 ? fixed : `Trả lời ${n}` }));
      }),
    );
    renderChat();
    await ask("Câu 1");
    await screen.findByText(fixed);
    await ask("Câu 2"); // 502: stays in the box, never enters the history
    await screen.findByText("Hệ thống đang bận.");
    expect(box()).toHaveValue("Câu 2");
    await userEvent.click(screen.getByRole("button", { name: "Thử lại" }));
    await screen.findByText("Trả lời 3");
    expect(bodies.map((b) => b.history)).toEqual([
      [],
      [
        { role: "user", text: "Câu 1" },
        { role: "assistant", text: fixed },
      ],
      [
        { role: "user", text: "Câu 1" },
        { role: "assistant", text: fixed },
      ],
    ]);
    expect(bodies[2]!.message).toBe("Câu 2");

    for (let i = 4; i <= 8; i++) await ask(`Câu ${i}`);
    await screen.findByText("Trả lời 8");
    const last = bodies.at(-1)!;
    expect(last.message).toBe("Câu 8");
    // 12 turns happened (Câu 1 … Câu 7 with their answers; the failed try is not one): the last 10, oldest first.
    expect(last.history).toEqual([
      { role: "user", text: "Câu 2" },
      { role: "assistant", text: "Trả lời 3" },
      { role: "user", text: "Câu 4" },
      { role: "assistant", text: "Trả lời 4" },
      { role: "user", text: "Câu 5" },
      { role: "assistant", text: "Trả lời 5" },
      { role: "user", text: "Câu 6" },
      { role: "assistant", text: "Trả lời 6" },
      { role: "user", text: "Câu 7" },
      { role: "assistant", text: "Trả lời 7" },
    ]);
  });
});

describe("while the assistant works", () => {
  it("shows the question, 'Trợ lý đang xem dữ liệu…' and locks the box and the button until the answer comes", async () => {
    let release: () => void = () => {};
    const gate = new Promise<void>((r) => (release = r));
    server.use(
      http.post("*/api/seller/assistant", async () => {
        await gate;
        return HttpResponse.json(reply({ answer_vi: "Xong rồi." }));
      }),
    );
    renderChat();
    await ask("Câu hỏi chậm");
    expect(await screen.findByTestId("assistant-waiting")).toHaveTextContent("Trợ lý đang xem dữ liệu…");
    expect(screen.getByText("Câu hỏi chậm", { selector: "div" })).toBeInTheDocument();
    expect(box()).toBeDisabled();
    expect(sendButton()).toBeDisabled();
    expect(bodies).toHaveLength(1);
    release();
    expect(await screen.findByText("Xong rồi.")).toBeInTheDocument();
    expect(screen.queryByTestId("assistant-waiting")).not.toBeInTheDocument();
    expect(box()).toBeEnabled();
  });
});

describe("failures of endpoint 32", () => {
  it("429: the server's sentence, the box locks and keeps the text", async () => {
    updateSettings({ assistantOutcome: "rate_limited" });
    renderChat();
    await ask("Câu thứ 31");
    expect(await screen.findByTestId("assistant-error")).toHaveTextContent("Hôm nay bạn đã hỏi đủ 30 câu.");
    expect(box()).toBeDisabled();
    expect(box()).toHaveValue("Câu thứ 31");
    expect(sendButton()).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Thử lại" })).not.toBeInTheDocument();
  });

  it("503: the server's sentence, the question stays to send later", async () => {
    updateSettings({ assistantOutcome: "daily_cap" });
    renderChat();
    await ask("Hỏi lại sau");
    expect(await screen.findByTestId("assistant-error")).toHaveTextContent("Hệ thống đã đạt giới hạn trong ngày. Bạn quay lại vào ngày mai nhé.");
    expect(box()).toHaveValue("Hỏi lại sau");
    expect(box()).toBeEnabled();
    updateSettings({ assistantOutcome: "ok" });
    await userEvent.click(sendButton());
    await screen.findByTestId("assistant-reply");
    expect(screen.queryByTestId("assistant-error")).not.toBeInTheDocument();
  });

  it("502: the server's sentence and 'Thử lại', which sends the same question", async () => {
    updateSettings({ assistantOutcome: "ai_unavailable" });
    renderChat();
    await ask("Câu cần thử lại");
    expect(await screen.findByTestId("assistant-error")).toHaveTextContent("Hệ thống đang bận. Bạn thử gửi lại sau ít phút.");
    expect(box()).toHaveValue("Câu cần thử lại");
    updateSettings({ assistantOutcome: "ok" });
    await userEvent.click(screen.getByRole("button", { name: "Thử lại" }));
    await screen.findByTestId("assistant-reply");
    expect(bodies.map((b) => b.message)).toEqual(["Câu cần thử lại", "Câu cần thử lại"]);
    expect(box()).toHaveValue("");
  });

  it("lost connection, and a gateway cut without the error envelope: 'Không kết nối được, bạn thử lại.'", async () => {
    updateSettings({ assistantOutcome: "network" });
    renderChat();
    await ask("Mất mạng");
    expect(await screen.findByTestId("assistant-error")).toHaveTextContent("Không kết nối được, bạn thử lại.");
    expect(box()).toHaveValue("Mất mạng");

    updateSettings({ assistantOutcome: "ok" });
    server.use(http.post("*/api/seller/assistant", () => new HttpResponse("Endpoint request timed out", { status: 504 })));
    await userEvent.click(screen.getByRole("button", { name: "Thử lại" }));
    await waitFor(() => expect(screen.getByTestId("assistant-error")).toHaveTextContent("Không kết nối được, bạn thử lại."));
    expect(box()).toHaveValue("Mất mạng");
  });

  it("400: shows the server's message and keeps the question", async () => {
    server.use(failWith(400, "validation_failed", "Dữ liệu gửi lên chưa hợp lệ. Bạn kiểm tra lại rồi thử lại."));
    renderChat();
    await ask("Câu hỏi");
    expect(await screen.findByTestId("assistant-error")).toHaveTextContent("Dữ liệu gửi lên chưa hợp lệ.");
    expect(box()).toHaveValue("Câu hỏi");
  });

  it("an error leaves no bubble of the question in the conversation", async () => {
    server.use(failWith(503, "daily_cap_reached", "Hệ thống đã đạt giới hạn trong ngày."));
    renderChat();
    await ask("Không có bong bóng");
    await screen.findByTestId("assistant-error");
    expect(within(screen.getByRole("log")).queryByText("Không có bong bóng")).not.toBeInTheDocument();
  });
});

describe("questions left today", () => {
  it("shows 'Còn n câu hỏi hôm nay.' only below 5", async () => {
    server.use(answerWith(reply({ messages_left_today: 5 })));
    renderChat();
    await ask("Một");
    await screen.findByTestId("assistant-reply");
    expect(screen.queryByTestId("assistant-left")).not.toBeInTheDocument();
    server.use(answerWith(reply({ messages_left_today: 4 })));
    await ask("Hai");
    expect(await screen.findByTestId("assistant-left")).toHaveTextContent("Còn 4 câu hỏi hôm nay.");
    server.use(answerWith(reply({ messages_left_today: 0 })));
    await ask("Ba");
    await waitFor(() => expect(screen.getByTestId("assistant-left")).toHaveTextContent("Còn 0 câu hỏi hôm nay."));
  });
});

describe("privacy", () => {
  it("keeps the conversation in memory only: not in localStorage, sessionStorage or the URL", async () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    const { router } = renderChat();
    await ask("Bí mật của khách 0912345678");
    await screen.findByTestId("assistant-reply");
    const stored = [...setItem.mock.calls.map((c) => String(c[1])), ...Object.values({ ...localStorage }), ...Object.values({ ...sessionStorage })];
    expect(stored.some((v) => v.includes("Bí mật của khách"))).toBe(false);
    expect(stored.some((v) => v.includes("Đây là các yêu cầu") || v.includes("Đây là"))).toBe(false);
    expect(router.state.location.search + router.state.location.hash).toBe("");
    expect(decodeURIComponent(router.state.location.pathname)).not.toContain("Bí mật");
  });
});
