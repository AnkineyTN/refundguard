import { fireEvent, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { buyerHandlers } from "@/mocks/handlers/buyer";
import { clearJar, getBuyerCookie, setBuyerCookie } from "@/mocks/jar";
import { getState, resetStore, transact, updateSettings } from "@/mocks/store";
import { createRequest } from "@/mocks/store/request";
import { renderRoutes } from "@/test/render";
import CapturePage from "./CapturePage";
import ShopPage from "./ShopPage";

/**
 * F2b (prod 03/12, DH-ZC5H66): WebKit keeps a `410` without cache headers for 365 days. After (21) answered
 * `410 session_expired` once, Safari replayed that answer to every capture page of every tab (a private tab has its
 * own cache, so it worked). The cache of a real browser is a fake `fetch` here: a GET whose `cache` is not "no-store"
 * and whose URL is stored gets the stored answer without reaching the server.
 */

const EXPIRED = "Phiên chụp đã hết hạn (30 phút). Liên hệ shop để được mở lại yêu cầu.";
const SHOP = "k7m4q2xa";
const SESSION_URL = new URL("/api/buyer/session", globalThis.location?.origin ?? "http://localhost").toString();

const server = setupServer(...buyerHandlers);

const track = { readyState: "live", addEventListener: vi.fn(), stop: vi.fn() };
const stream = { getVideoTracks: () => [track], getTracks: () => [track] } as unknown as MediaStream;

let realFetch: typeof fetch;
let httpCache: Map<string, Response>;
let served: string[];

/** A shared HTTP cache in front of `fetch`: what Safari did with the 410. */
function installHttpCache() {
  httpCache = new Map();
  served = [];
  realFetch = globalThis.fetch;
  globalThis.fetch = ((input: RequestInfo | URL, init?: RequestInit) => {
    const method = (init?.method ?? (input instanceof Request ? input.method : "GET")).toUpperCase();
    const url = input instanceof Request ? input.url : String(input);
    const stored = httpCache.get(url);
    if (method === "GET" && init?.cache !== "no-store" && stored) {
      served.push(url);
      return Promise.resolve(stored.clone());
    }
    return realFetch(input, init);
  }) as typeof fetch;
}

beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
beforeEach(() => {
  resetStore();
  clearJar();
  updateSettings({ latency: "fast", scenario: "all_pass" });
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
  installHttpCache();
});
afterEach(() => {
  globalThis.fetch = realFetch;
  server.resetHandlers();
  vi.restoreAllMocks();
});
afterAll(() => server.close());

const routes = [
  { path: "/s/:shopId", element: <ShopPage /> },
  { path: "/capture", element: <CapturePage /> },
];

/** What the browser stored when (21) answered 410 once, in an earlier visit. */
function store410() {
  httpCache.set(
    SESSION_URL,
    new Response(JSON.stringify({ error: { code: "session_expired", message_vi: EXPIRED, details: {} } }), {
      status: 410,
      headers: { "Content-Type": "application/json; charset=utf-8" },
    }),
  );
}

/** An older request of ANOTHER order, whose session ran out. The new tab has no cookie for it. */
function staleSessionInStore() {
  const out = transact((s, c) =>
    createRequest(s, c, SHOP, {
      order_code: "DH-7K2Q9M",
      buyer_name: "Minh",
      buyer_email: "minh@example.com",
      consent: true,
      items: [{ item_id: "i1", complaint_text: "Bình bị nứt ở đáy." }],
    }),
  );
  setBuyerCookie({ request_id: out.requestId, dev: out.dev });
  transact((s) => {
    s.sessions[out.requestId]!.expires_at = Date.now() - 1000;
  });
  clearJar(); // a new tab: no session cookie of the old request
  return out.requestId;
}

async function sendOrder() {
  await userEvent.type(await screen.findByLabelText("Mã đơn hàng"), "DH-3P8XWA");
  await userEvent.click(screen.getByRole("button", { name: "Xác nhận" }));
  await userEvent.type(await screen.findByLabelText("Sản phẩm này gặp vấn đề gì?"), "Áo bị rách ở tay.");
  await userEvent.type(screen.getByLabelText("Họ tên"), "Trần Minh");
  await userEvent.type(screen.getByLabelText("Email"), "minh@example.com");
  await userEvent.click(screen.getByRole("checkbox", { name: /Tôi đồng ý/ }));
  await userEvent.click(screen.getByRole("button", { name: "Gửi yêu cầu" }));
}

describe("a new tab whose browser cache holds a 410 of (21)", () => {
  it("captures a different order from its first request, never reading the stored 410", async () => {
    const oldId = staleSessionInStore();
    store410();
    renderRoutes(routes, `/s/${SHOP}`); // a fresh QueryClient
    await sendOrder();
    expect(await screen.findByRole("button", { name: "Bật camera và bắt đầu" })).toBeInTheDocument();
    // Any wording of the capture page's "expired" line (F3 changed it): the stored 410 must never reach the page.
    expect(screen.queryByText(/Phiên chụp đã hết hạn/)).not.toBeInTheDocument();
    expect(served).toEqual([]); // (21) went to the server
    expect(getBuyerCookie()!.request_id).not.toBe(oldId);
  });

  it("start calls (24) for the new session", async () => {
    const oldId = staleSessionInStore();
    store410();
    renderRoutes(routes, `/s/${SHOP}`);
    await sendOrder();
    fireEvent.click(await screen.findByRole("button", { name: "Bật camera và bắt đầu" }));
    expect(await screen.findByTestId("beat-items")).toBeInTheDocument();
    const fresh = getState().sessions[getBuyerCookie()!.request_id]!;
    expect(fresh.request_id).not.toBe(oldId);
    expect(fresh.beats[0]!.status).toBe("issued");
  });

  it("the fake cache is real: without no-store a stored 410 would be replayed", async () => {
    store410();
    const res = await globalThis.fetch(SESSION_URL);
    expect(res.status).toBe(410);
    expect(served).toEqual([SESSION_URL]);
  });
});
