import type { AssistantReply, AssistantRequest } from "@refundguard/contracts/types";
import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { sellerHandlers } from "@/mocks/handlers/seller";
import { clearJar, setSellerCookie } from "@/mocks/jar";
import { resetStore, updateSettings } from "@/mocks/store";
import { renderRoutes } from "@/test/render";
import { AssistantPanel } from "./AssistantPanel";
import { AssistantProvider } from "./AssistantProvider";

const ID = "01KB30B4C6D8E0F2G4H6J8K0M2";

const server = setupServer(...sellerHandlers);
let bodies: AssistantRequest[] = [];

/** The recognizer of the browser, as a test double: the test plays what the browser would do. */
class FakeRecognition {
  static last: FakeRecognition | null = null;
  static count = 0;
  lang = "";
  interimResults = false;
  continuous = false;
  onresult: ((e: { results: { isFinal: boolean; 0: { transcript: string } }[] }) => void) | null = null;
  onerror: ((e: { error?: string }) => void) | null = null;
  onend: (() => void) | null = null;
  start = vi.fn();
  stop = vi.fn();
  abort = vi.fn();
  constructor() {
    FakeRecognition.last = this;
    FakeRecognition.count++;
  }
}
const rec = () => FakeRecognition.last!;
/** The browser delivers what it has heard so far; the last part may be final. */
const hear = (parts: [text: string, isFinal: boolean][]) =>
  act(() => {
    rec().onresult?.({ results: parts.map(([transcript, isFinal]) => ({ isFinal, 0: { transcript } })) });
  });
const endListening = () => act(() => rec().onend?.());

class FakeUtterance {
  lang = "";
  voice: unknown = null;
  constructor(public text: string) {}
}
const synth = { speak: vi.fn(), cancel: vi.fn(), getVoices: vi.fn(() => [{ lang: "en-US", name: "en" }, { lang: "vi-VN", name: "vi" }]) };

const win = window as unknown as Record<string, unknown>;
const installRecognition = () => (win.SpeechRecognition = FakeRecognition);
const installSynthesis = () => {
  win.speechSynthesis = synth;
  win.SpeechSynthesisUtterance = FakeUtterance;
};

beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
beforeEach(() => {
  resetStore();
  clearJar();
  bodies = [];
  FakeRecognition.last = null;
  FakeRecognition.count = 0;
  for (const fn of [synth.speak, synth.cancel]) fn.mockClear();
  updateSettings({ latency: "fast", scenario: "all_pass" });
  setSellerCookie({ shop_id: "k7m4q2xa" });
  server.events.on("request:start", async ({ request }) => {
    if (request.url.endsWith("/api/seller/assistant")) bodies.push((await request.clone().json()) as AssistantRequest);
  });
});
afterEach(() => {
  server.events.removeAllListeners();
  server.resetHandlers();
  for (const key of ["SpeechRecognition", "webkitSpeechRecognition", "speechSynthesis", "SpeechSynthesisUtterance"]) delete win[key];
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
    ],
    "/seller/requests",
  );

const box = () => screen.getByLabelText("Câu hỏi cho trợ lý");
const mic = () => screen.getByRole("button", { name: "Nói câu hỏi" });
const readToggle = () => screen.getByRole("button", { name: "Đọc câu trả lời" });
const reply = (over: Partial<AssistantReply> = {}): AssistantReply => ({ answer_vi: "Đây là câu trả lời.", cited_request_ids: [], drafts: [], steps: [], messages_left_today: 29, ...over });
const answerWith = (r: AssistantReply) => http.post("*/api/seller/assistant", () => HttpResponse.json(r));
async function ask(text: string) {
  await userEvent.type(box(), text);
  await userEvent.click(screen.getByRole("button", { name: "Gửi câu hỏi" }));
}

describe("a browser without speech", () => {
  it("shows neither button and the chat works as before", async () => {
    server.use(answerWith(reply()));
    renderChat();
    expect(screen.queryByRole("button", { name: "Nói câu hỏi" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Đọc câu trả lời" })).not.toBeInTheDocument();
    expect(screen.queryByTestId("assistant-voice-error")).not.toBeInTheDocument();
    await ask("Chào");
    expect(await screen.findByText("Đây là câu trả lời.")).toBeInTheDocument();
  });

  it("each part hides alone: recognition without synthesis, and the other way round", () => {
    installRecognition();
    const first = renderChat();
    expect(mic()).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Đọc câu trả lời" })).not.toBeInTheDocument();
    first.unmount();
    delete win.SpeechRecognition;
    installSynthesis();
    renderChat();
    expect(readToggle()).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Nói câu hỏi" })).not.toBeInTheDocument();
  });

  it("the webkit name counts too", () => {
    win.webkitSpeechRecognition = FakeRecognition;
    renderChat();
    expect(mic()).toBeInTheDocument();
  });
});

describe("the microphone", () => {
  beforeEach(() => {
    installRecognition();
  });

  it("starts listening in vi-VN with interim results and shows the pressed state", async () => {
    renderChat();
    expect(mic()).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(mic());
    expect(FakeRecognition.count).toBe(1);
    expect(rec().lang).toBe("vi-VN");
    expect(rec().interimResults).toBe(true);
    expect(rec().start).toHaveBeenCalledTimes(1);
    expect(mic()).toHaveAttribute("aria-pressed", "true");
  });

  it("the interim words fill the box as they come; the final one with the end sends the trimmed question once", async () => {
    server.use(answerWith(reply()));
    renderChat();
    await userEvent.click(mic());
    hear([["hồ sơ nào", false]]);
    expect(box()).toHaveValue("hồ sơ nào");
    hear([["hồ sơ nào cần xem trước  ", true]]);
    endListening();
    expect(await screen.findByText("Đây là câu trả lời.")).toBeInTheDocument();
    expect(bodies).toEqual([{ message: "hồ sơ nào cần xem trước", history: [] }]);
    expect(box()).toHaveValue("");
    expect(mic()).toHaveAttribute("aria-pressed", "false");
  });

  it("a final result alone is enough, and the end that follows does not send a second time", async () => {
    server.use(answerWith(reply()));
    renderChat();
    await userEvent.click(mic());
    hear([["một câu", true]]);
    endListening();
    await screen.findByText("Đây là câu trả lời.");
    expect(bodies).toHaveLength(1);
    expect(rec().stop).toHaveBeenCalled();
  });

  it("nothing heard, or only blanks: nothing is sent", async () => {
    renderChat();
    await userEvent.click(mic());
    hear([["   ", true]]);
    endListening();
    expect(mic()).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(mic());
    endListening();
    expect(bodies).toEqual([]);
    expect(screen.queryByTestId("assistant-waiting")).not.toBeInTheDocument();
  });

  it("pressing again while listening stops, sends nothing and leaves the words in the box", async () => {
    renderChat();
    await userEvent.click(mic());
    hear([["câu chưa xong", false]]);
    await userEvent.click(mic());
    expect(rec().stop).toHaveBeenCalledTimes(1);
    expect(mic()).toHaveAttribute("aria-pressed", "false");
    endListening(); // the browser ends the session after stop()
    expect(bodies).toEqual([]);
    expect(box()).toHaveValue("câu chưa xong");
    expect(screen.getByRole("button", { name: "Gửi câu hỏi" })).toBeEnabled();
  });

  it("an error stops the listening, says it in one line and leaves the chat alone", async () => {
    server.use(answerWith(reply()));
    renderChat();
    await userEvent.type(box(), "câu đã gõ");
    await userEvent.click(mic());
    act(() => rec().onerror?.({ error: "not-allowed" }));
    endListening();
    expect(screen.getByTestId("assistant-voice-error")).toHaveTextContent("Không nghe được, bạn thử lại hoặc gõ câu hỏi.");
    expect(mic()).toHaveAttribute("aria-pressed", "false");
    expect(box()).toHaveValue("câu đã gõ");
    expect(bodies).toEqual([]);
    // The chat still works, and the next try clears the line.
    await userEvent.click(screen.getByRole("button", { name: "Gửi câu hỏi" }));
    expect(await screen.findByText("Đây là câu trả lời.")).toBeInTheDocument();
    await userEvent.click(mic());
    expect(screen.queryByTestId("assistant-voice-error")).not.toBeInTheDocument();
  });

  it("a recognizer that cannot start is an error line, not a crash", async () => {
    renderChat();
    win.SpeechRecognition = class extends FakeRecognition {
      override start = vi.fn(() => {
        throw new Error("InvalidStateError");
      });
    };
    await userEvent.click(mic());
    expect(screen.getByTestId("assistant-voice-error")).toBeInTheDocument();
    expect(mic()).toHaveAttribute("aria-pressed", "false");
  });

  it("is off while the assistant works, like the send button", async () => {
    let release: () => void = () => {};
    const gate = new Promise<void>((r) => (release = r));
    server.use(
      http.post("*/api/seller/assistant", async () => {
        await gate;
        return HttpResponse.json(reply());
      }),
    );
    renderChat();
    await ask("Câu hỏi chậm");
    expect(await screen.findByTestId("assistant-waiting")).toBeInTheDocument();
    expect(mic()).toBeDisabled();
    release();
    await screen.findByText("Đây là câu trả lời.");
    expect(mic()).toBeEnabled();
  });

  it("words spoken after text already typed are added to it", async () => {
    renderChat();
    await userEvent.type(box(), "Về đơn A,");
    await userEvent.click(mic());
    hear([["hồ sơ nào nghi giả", false]]);
    expect(box()).toHaveValue("Về đơn A, hồ sơ nào nghi giả");
  });

  it("a question sent by Enter while listening ends the listening", async () => {
    server.use(answerWith(reply()));
    renderChat();
    await userEvent.click(mic());
    hear([["hỏi nhanh", false]]);
    await userEvent.type(box(), "{Enter}");
    await screen.findByText("Đây là câu trả lời.");
    expect(bodies).toHaveLength(1);
    expect(rec().abort).toHaveBeenCalled();
    expect(mic()).toHaveAttribute("aria-pressed", "false");
  });

  it("closing the chat while listening aborts the recognizer", async () => {
    const { unmount } = renderChat();
    await userEvent.click(mic());
    unmount();
    expect(rec().abort).toHaveBeenCalled();
  });
});

describe("reading the answer aloud", () => {
  beforeEach(() => {
    installSynthesis();
  });

  const spoken = () => synth.speak.mock.calls.map((c) => c[0] as FakeUtterance);

  it("is off at the start and reads nothing", async () => {
    server.use(answerWith(reply()));
    renderChat();
    expect(readToggle()).toHaveAttribute("aria-pressed", "false");
    await ask("Chào");
    await screen.findByText("Đây là câu trả lời.");
    expect(synth.speak).not.toHaveBeenCalled();
  });

  it("when on, the next answer is read in vi-VN with a vi voice, as plain words without the link markup", async () => {
    server.use(answerWith(reply({ answer_vi: `Xem [yêu cầu](https://x.vn/a) tại https://x.vn/b, mã yêu cầu ${ID} cần xử lý.`, cited_request_ids: [ID] })));
    renderChat();
    await userEvent.click(readToggle());
    expect(readToggle()).toHaveAttribute("aria-pressed", "true");
    await ask("Hồ sơ nào?");
    await screen.findByTestId("assistant-answer");
    expect(synth.speak).toHaveBeenCalledTimes(1);
    const [u] = spoken();
    expect(u!.lang).toBe("vi-VN");
    expect(u!.voice).toEqual({ lang: "vi-VN", name: "vi" });
    expect(u!.text).toBe(`Xem yêu cầu tại , mã yêu cầu ${ID} cần xử lý.`);
  });

  it("without a vi voice it still reads, with the language set", async () => {
    synth.getVoices.mockReturnValueOnce([]);
    server.use(answerWith(reply()));
    renderChat();
    await userEvent.click(readToggle());
    await ask("Chào");
    await screen.findByTestId("assistant-answer");
    expect(spoken()[0]!.lang).toBe("vi-VN");
    expect(spoken()[0]!.voice).toBeNull();
  });

  it("turning it off cancels what is being read, and the next answer is silent", async () => {
    server.use(answerWith(reply()));
    renderChat();
    await userEvent.click(readToggle());
    await ask("Một");
    await screen.findByText("Đây là câu trả lời.");
    synth.cancel.mockClear();
    await userEvent.click(readToggle());
    expect(synth.cancel).toHaveBeenCalledTimes(1);
    expect(readToggle()).toHaveAttribute("aria-pressed", "false");
    synth.speak.mockClear();
    await ask("Hai");
    await screen.findAllByText("Đây là câu trả lời.");
    expect(synth.speak).not.toHaveBeenCalled();
  });

  it("a new question cancels the voice, even when reading is on", async () => {
    server.use(answerWith(reply()));
    renderChat();
    await userEvent.click(readToggle());
    await userEvent.type(box(), "Câu mới");
    synth.cancel.mockClear();
    await userEvent.click(screen.getByRole("button", { name: "Gửi câu hỏi" }));
    expect(synth.cancel).toHaveBeenCalled();
    await screen.findByText("Đây là câu trả lời.");
  });

  it("closing the chat cancels the voice", () => {
    const { unmount } = renderChat();
    synth.cancel.mockClear();
    unmount();
    expect(synth.cancel).toHaveBeenCalled();
  });

  it("an answer that was already there when the chat opens is not read when the switch is turned on", async () => {
    server.use(answerWith(reply()));
    renderChat();
    await ask("Trước");
    await screen.findByText("Đây là câu trả lời.");
    await userEvent.click(readToggle());
    expect(synth.speak).not.toHaveBeenCalled();
  });

  it("pressing the microphone while an answer is read stops the voice first, then starts listening (G2b)", async () => {
    installRecognition();
    server.use(answerWith(reply()));
    renderChat();
    await userEvent.click(readToggle());
    await ask("Một");
    await screen.findByText("Đây là câu trả lời.");
    expect(synth.speak).toHaveBeenCalledTimes(1);
    synth.cancel.mockClear();
    await userEvent.click(mic());
    expect(synth.cancel).toHaveBeenCalledTimes(1);
    expect(rec().start).toHaveBeenCalledTimes(1);
    // The voice would reach the microphone: it stops before the recognizer starts.
    expect(synth.cancel.mock.invocationCallOrder[0]!).toBeLessThan(rec().start.mock.invocationCallOrder[0]!);
    expect(mic()).toHaveAttribute("aria-pressed", "true");
    expect(readToggle()).toHaveAttribute("aria-pressed", "true");
  });
});
