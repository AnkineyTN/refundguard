import type { CaptureMeta } from "@refundguard/contracts/types";
import { fireEvent, screen } from "@testing-library/react";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { buyerHandlers } from "@/mocks/handlers/buyer";
import { clearJar, setBuyerCookie } from "@/mocks/jar";
import { resetStore, transact, updateSettings } from "@/mocks/store";
import { createRequest } from "@/mocks/store/request";
import { completeBeat, nextBeat, recordUpload, uploadUrls } from "@/mocks/store/session";
import { renderRoutes } from "@/test/render";
import CapturePage from "./CapturePage";

const server = setupServer(...buyerHandlers);

const track = { readyState: "live", addEventListener: vi.fn(), stop: vi.fn() };
const stream = { getVideoTracks: () => [track], getTracks: () => [track] } as unknown as MediaStream;

beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
beforeEach(() => {
  resetStore();
  clearJar();
  updateSettings({ latency: "fast" });
  // A phone with a working camera, so the page goes straight to the capture screen.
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

/** An order of a cup x2 and earbuds x1, a request for both, and the overview beat already passed (on another device). */
function sessionWithOverviewDone() {
  return transact((s, c) => {
    const { requestId, dev } = createRequest(s, c, "k7m4q2xa", {
      order_code: "DH-CUP2X2",
      buyer_name: "Minh",
      buyer_email: "minh@example.com",
      consent: true,
      items: [
        { item_id: "i1", complaint_text: "Cốc bị nứt ở quai." },
        { item_id: "i2", complaint_text: "Tai nghe bị mẻ ở vỏ." },
      ],
    });
    nextBeat(s, c, requestId, dev, { camera_ready: true });
    const urls = uploadUrls(s, c, requestId, dev, 1);
    urls.frames.forEach((f) => recordUpload(s, c, f.upload_url, 1000));
    completeBeat(s, c, requestId, dev, 1, { attempt: urls.attempt, capture_meta: meta(new Date(c.now).toISOString()) });
    return { requestId, dev };
  });
}

describe("CapturePage opened straight, with no router state (the session moved to a phone)", () => {
  it("takes the quantities from the server: the intro sentence and the reminder on the frame", async () => {
    const { requestId, dev } = sessionWithOverviewDone();
    setBuyerCookie({ request_id: requestId, dev });
    renderRoutes([{ path: "/capture", element: <CapturePage /> }], "/capture");

    expect(await screen.findByText("Mỗi sản phẩm chỉ cần chụp một chiếc.")).toBeInTheDocument();
    expect(screen.queryByTestId("claimed-items")).not.toBeInTheDocument(); // nothing came from the router

    fireEvent.click(screen.getByRole("button", { name: "Tiếp tục chụp" }));
    expect(await screen.findByTestId("beat-reminder")).toHaveTextContent("Chụp 1 chiếc Cốc gốm men lam bị lỗi");
  });

  it("shows no reminder and no sentence when every line has quantity 1", async () => {
    const { requestId, dev } = transact((s, c) => {
      const out = createRequest(s, c, "k7m4q2xa", {
        order_code: "DH-3P8XWA",
        buyer_name: "Minh",
        buyer_email: "minh@example.com",
        consent: true,
        items: [{ item_id: "i1", complaint_text: "Áo bị rách ở tay." }],
      });
      nextBeat(s, c, out.requestId, out.dev, { camera_ready: true });
      const urls = uploadUrls(s, c, out.requestId, out.dev, 1);
      urls.frames.forEach((f) => recordUpload(s, c, f.upload_url, 1000));
      completeBeat(s, c, out.requestId, out.dev, 1, { attempt: urls.attempt, capture_meta: meta(new Date(c.now).toISOString()) });
      return out;
    });
    setBuyerCookie({ request_id: requestId, dev });
    renderRoutes([{ path: "/capture", element: <CapturePage /> }], "/capture");

    fireEvent.click(await screen.findByRole("button", { name: "Tiếp tục chụp" }));
    expect(await screen.findByTestId("beat-items")).toBeInTheDocument();
    expect(screen.queryByTestId("beat-reminder")).not.toBeInTheDocument();
    expect(screen.queryByText("Mỗi sản phẩm chỉ cần chụp một chiếc.")).not.toBeInTheDocument();
  });
});
