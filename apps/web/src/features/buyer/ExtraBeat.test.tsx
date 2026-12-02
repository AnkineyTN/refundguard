import type { BuyerSession, CaptureMeta } from "@refundguard/contracts/types";
import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import extraPendingExample from "../../../../../contracts/examples/valid/buyer_session.extra-pending.json";
import { buyerHandlers } from "@/mocks/handlers/buyer";
import { clearJar, setBuyerCookie } from "@/mocks/jar";
import { resetStore, transact, updateSettings } from "@/mocks/store";
import { createRequest } from "@/mocks/store/request";
import { completeBeat, nextBeat, recordUpload, uploadUrls } from "@/mocks/store/session";
import { settle } from "@/mocks/store/verdict";
import { renderRoutes } from "@/test/render";
import { AssessmentWait, WAIT_MAX_MS } from "./AssessmentWait";
import CapturePage from "./CapturePage";
import SubmittedPage, { DONE_POLL_MS } from "./SubmittedPage";

// jsdom cannot encode a video frame to JPEG: every grab returns a small blob.
vi.mock("@/camera/encode", async (orig) => ({
  ...(await orig<typeof import("@/camera/encode")>()),
  captureJpeg: () => Promise.resolve(new Blob([new Uint8Array(1000)], { type: "image/jpeg" })),
}));

const server = setupServer(...buyerHandlers);

const track = { readyState: "live", addEventListener: vi.fn(), stop: vi.fn() };
const stream = { getVideoTracks: () => [track], getTracks: () => [track] } as unknown as MediaStream;

beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
beforeEach(() => {
  resetStore();
  clearJar();
  updateSettings({ latency: "fast", scenario: "extra_beat" });
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue("Mozilla/5.0 (Linux; Android 14; Pixel 8) Mobile");
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true,
    value: {
      enumerateDevices: () => Promise.resolve([{ kind: "videoinput" }]),
      getUserMedia: () => Promise.resolve(stream),
    },
  });
  vi.spyOn(HTMLMediaElement.prototype, "readyState", "get").mockReturnValue(4);
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
});
afterEach(() => {
  server.resetHandlers();
  vi.useRealTimers();
  vi.restoreAllMocks();
});
afterAll(() => server.close());

const meta = (at: string): CaptureMeta => ({
  beat_shown_at_client: at,
  frame_captured_at_client: [at, at, at],
  camera_label: "Back Camera",
  facing_mode: "environment",
  track_width: 1920,
  track_height: 1080,
  device_is_mobile: true,
  hidden_count: 0,
  camera_restarted: false,
  user_agent: "test",
});

/** A one-item request (scenario extra_beat) with its 3 first beats done; `settled` also runs the first assessment. */
function firstBeatsDone({ settled, beats = [1, 2, 3] }: { settled: boolean; beats?: number[] }) {
  const ids = transact((s, c) => {
    const { requestId, dev } = createRequest(s, c, "k7m4q2xa", {
      order_code: "DH-7K2Q9M",
      buyer_name: "Minh",
      buyer_email: "minh@example.com",
      consent: true,
      items: [{ item_id: "i1", complaint_text: "Bình bị mẻ ở miệng bình." }],
    });
    for (const index of beats) {
      nextBeat(s, c, requestId, dev, { camera_ready: true });
      const urls = uploadUrls(s, c, requestId, dev, index);
      urls.frames.forEach((f) => recordUpload(s, c, f.upload_url, 1000));
      completeBeat(s, c, requestId, dev, index, { attempt: urls.attempt, capture_meta: meta(new Date(c.now).toISOString()) });
    }
    const req = s.requests[requestId]!;
    req.assess_ready_at = settled ? c.now : c.now + 3_600_000;
    if (settled) settle(s, c);
    return { requestId, dev };
  });
  setBuyerCookie({ request_id: ids.requestId, dev: ids.dev });
  return ids;
}

const sessionReply = (body: BuyerSession, calls?: { n: number }) =>
  http.get("*/api/buyer/session", () => {
    if (calls) calls.n++;
    return HttpResponse.json(body);
  });

const example = extraPendingExample as BuyerSession;

const renderCapture = () =>
  renderRoutes(
    [
      { path: "/capture", element: <CapturePage /> },
      { path: "/done", element: <p>done page</p> },
    ],
    "/capture",
  );

const sessionError = (status: number, code: string) =>
  http.get("*/api/buyer/session", () => HttpResponse.json({ error: { code, message_vi: "Lỗi.", details: {} } }, { status }));

describe("capture page with an extra beat (P1)", () => {
  it("waits while assessing, then offers the extra beat and shows it as 'Chụp thêm 1/1'", async () => {
    const { requestId } = firstBeatsDone({ settled: false });
    renderRoutes([{ path: "/capture", element: <CapturePage /> }], "/capture");
    expect(await screen.findByText("Đang thẩm định, vui lòng chờ…")).toBeInTheDocument();

    // The first assessment ends: the next poll (every 2 s) sees extra_pending.
    transact((s, c) => {
      s.requests[requestId]!.assess_ready_at = c.now;
    });
    const intro = await screen.findByTestId("extra-intro", {}, { timeout: 5000 });
    expect(intro).toHaveTextContent("Cần chụp thêm 1 nhịp cho Bình gốm men lam");
    expect(intro).toHaveTextContent(/\d\d:\d\d/);
    expect(intro).not.toHaveTextContent(/Cần thêm bằng chứng|Vết hỏng|điểm/);

    await userEvent.click(screen.getByRole("button", { name: "Chụp thêm" }));
    expect(await screen.findByText(/Chụp thêm 1\/1 · Lần 1\/2/)).toBeInTheDocument();
    expect(screen.getByTestId("beat-items")).toHaveTextContent("Chụp thêm sản phẩm:");
    expect(screen.getByTestId("role-icon-extra")).toBeInTheDocument();
    expect(screen.getByTestId("beat-instruction").textContent).toMatch(/^Nhấc .+ lên và nghiêng sang (trái|phải)/);
  }, 10_000);

  it("P1 off: the last first beat → 'Hoàn tất' → a short wait → complete → /done", async () => {
    updateSettings({ scenario: "all_pass" });
    firstBeatsDone({ settled: false, beats: [1, 2] });
    renderCapture();
    await userEvent.click(await screen.findByRole("button", { name: "Tiếp tục chụp" }));
    expect(await screen.findByText(/Nhịp 3\/3 · Lần 1\/2/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Chụp" }));
    await userEvent.click(await screen.findByRole("button", { name: "Hoàn tất" }, { timeout: 10_000 }));
    expect(await screen.findByText("done page")).toBeInTheDocument();
    expect(track.stop).toHaveBeenCalled();
  }, 20_000);

  it.each([
    [410, "session_expired"],
    [500, "internal"],
  ])("goes to /done when endpoint 21 fails with %i while waiting", async (status, code) => {
    firstBeatsDone({ settled: false });
    renderCapture();
    expect(await screen.findByText("Đang thẩm định, vui lòng chờ…")).toBeInTheDocument();
    server.use(sessionError(status, code));
    expect(await screen.findByText("done page", {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.queryByText(/Phiên chụp đã hết hạn|Về trang chủ/)).not.toBeInTheDocument();
  }, 10_000);

  it("goes to /done when the extra beat timer ends and endpoint 21 then says 410", async () => {
    const now = Date.now();
    server.use(
      sessionReply({ ...example, server_now: new Date(now).toISOString(), extra_expires_at: new Date(now + 1000).toISOString() }),
    );
    renderCapture();
    expect(await screen.findByTestId("extra-intro")).toBeInTheDocument();
    server.use(sessionError(410, "session_expired"));
    expect(await screen.findByText("done page", {}, { timeout: 5000 })).toBeInTheDocument();
  }, 10_000);

  it("still shows the error when the very first read of endpoint 21 fails", async () => {
    server.use(sessionError(410, "session_expired"));
    renderCapture();
    expect(await screen.findByText(/hết hạn/)).toBeInTheDocument();
    expect(screen.queryByText("done page")).not.toBeInTheDocument();
  });
});

describe("AssessmentWait", () => {
  it("gives up after 90 s", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    server.use(sessionReply({ ...example, status: "assessing", extra_items: [], extra_expires_at: null }));
    const onGiveUp = vi.fn();
    renderRoutes([{ path: "/", element: <AssessmentWait onGiveUp={onGiveUp} /> }], "/");
    await screen.findByTestId("assessment-wait");
    await act(() => vi.advanceTimersByTimeAsync(WAIT_MAX_MS - 1000));
    expect(onGiveUp).not.toHaveBeenCalled();
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(onGiveUp).toHaveBeenCalled();
  });
});

describe("/done with an extra beat (P1)", () => {
  const captured = { claimed: [{ product_name: "Bình gốm men lam", quantity: 3 }], captured: true };
  const renderDone = (state: unknown) =>
    renderRoutes([{ path: "/done", element: <SubmittedPage /> }, { path: "/capture", element: <p>capture page</p> }], "/done").router.navigate("/done", { state });

  it("invites with a countdown on the server clock, then goes to /capture", async () => {
    // server_now far from the device clock: 65 s left only if the countdown uses server_now.
    server.use(sessionReply({ ...example, server_now: "2000-01-01T00:00:00.000Z", extra_expires_at: "2000-01-01T00:01:05.000Z" }));
    await renderDone(captured);
    const invite = await screen.findByTestId("extra-invite");
    expect(invite).toHaveTextContent("Người bán cần thêm 1 nhịp chụp cho Bình gốm men lam x3");
    expect(invite).toHaveTextContent(/01:0[45]/);
    expect(screen.getByText(/Người bán sẽ phản hồi qua email của bạn/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Xóa ảnh của tôi ngay/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Chụp thêm" }));
    expect(await screen.findByText("capture page")).toBeInTheDocument();
  });

  it("hides the invitation when its countdown reaches 0", async () => {
    server.use(sessionReply({ ...example, server_now: "2000-01-01T00:00:00.000Z", extra_expires_at: "2000-01-01T00:00:01.000Z" }));
    await renderDone(captured);
    expect(await screen.findByTestId("extra-invite")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByTestId("extra-invite")).not.toBeInTheDocument(), { timeout: 3000 });
    expect(screen.getByText("Đã gửi, người bán sẽ phản hồi")).toBeInTheDocument();
  });

  it("stops polling once the session is complete, and reads an old-style session (no P1 fields) without error", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const calls = { n: 0 };
    const { extra_expires_at: _e, extra_items: _i, server_now: _n, ...old } = example;
    server.use(sessionReply({ ...old, status: "complete" }, calls));
    await renderDone(captured);
    await waitFor(() => expect(calls.n).toBe(1));
    await act(() => vi.advanceTimersByTimeAsync(DONE_POLL_MS * 4));
    expect(calls.n).toBe(1);
    expect(screen.queryByTestId("extra-invite")).not.toBeInTheDocument();
  });

  it("polls every 5 s while assessing", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const calls = { n: 0 };
    server.use(sessionReply({ ...example, status: "assessing", extra_items: [], extra_expires_at: null, server_now: example.capture_expires_at.replace("08:30", "08:00") }, calls));
    await renderDone(captured);
    await waitFor(() => expect(calls.n).toBe(1));
    await act(() => vi.advanceTimersByTimeAsync(DONE_POLL_MS + 100));
    expect(calls.n).toBe(2);
  });

  it("never calls endpoint 21 for the group (c) only flow", async () => {
    const calls = { n: 0 };
    server.use(sessionReply(example, calls));
    await renderDone({ claimed: [{ product_name: "Áo thun", quantity: 1 }] });
    expect(await screen.findByTestId("claimed-items")).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 300));
    expect(calls.n).toBe(0);
  });
});
