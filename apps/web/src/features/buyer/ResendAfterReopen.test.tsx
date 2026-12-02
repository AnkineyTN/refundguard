import type { BuyerSession } from "@refundguard/contracts/types";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { buyerHandlers } from "@/mocks/handlers/buyer";
import { clearJar, getBuyerCookie, setBuyerCookie } from "@/mocks/jar";
import { getState, resetStore, transact, updateSettings } from "@/mocks/store";
import { reopen } from "@/mocks/store/inbox";
import { createRequest } from "@/mocks/store/request";
import { buyerKeys } from "@/queries/buyer";
import { renderRoutes } from "@/test/render";
import CapturePage from "./CapturePage";
import ShopPage from "./ShopPage";
import SubmittedPage from "./SubmittedPage";

/**
 * F2: the seller reopens a request, and the buyer sends it again in the same tab (the same QueryClient). The capture
 * page must belong to the NEW session, never to what the cache kept of the old one.
 */

const EXPIRED = "Phiên chụp đã hết hạn (30 phút). Bạn mở lại link của shop để gửi yêu cầu mới.";
const WAITING = "Đang thẩm định, vui lòng chờ…";
const SHOP = "k7m4q2xa";

const server = setupServer(...buyerHandlers);

const track = { readyState: "live", addEventListener: vi.fn(), stop: vi.fn() };
const stream = { getVideoTracks: () => [track], getTracks: () => [track] } as unknown as MediaStream;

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
});
afterEach(() => {
  server.resetHandlers();
  vi.restoreAllMocks();
});
afterAll(() => server.close());

const routes = [
  { path: "/s/:shopId", element: <ShopPage /> },
  { path: "/capture", element: <CapturePage /> },
  { path: "/done", element: <SubmittedPage /> },
];

/** The first round: the buyer sent DH-3P8XWA (one line) and holds its session cookie. */
function firstRound(): string {
  const out = transact((s, c) =>
    createRequest(s, c, SHOP, {
      order_code: "DH-3P8XWA",
      buyer_name: "Minh",
      buyer_email: "minh@example.com",
      consent: true,
      items: [{ item_id: "i1", complaint_text: "Áo bị rách ở tay." }],
    }),
  );
  setBuyerCookie({ request_id: out.requestId, dev: out.dev });
  return out.requestId;
}

/** Everything the page ever showed: a message that flashes for one render still counts. */
function watchText(): { seen: () => string } {
  let all = document.body.textContent ?? "";
  const observer = new MutationObserver(() => {
    all += `\n${document.body.textContent ?? ""}`;
  });
  observer.observe(document.body, { subtree: true, childList: true, characterData: true });
  return { seen: () => (observer.takeRecords(), all) };
}

async function sendAgain() {
  await userEvent.type(await screen.findByLabelText("Mã đơn hàng"), "DH-3P8XWA");
  await userEvent.click(screen.getByRole("button", { name: "Xác nhận" }));
  // A single open line is picked already.
  await userEvent.type(await screen.findByLabelText("Sản phẩm này gặp vấn đề gì?"), "Áo bị rách ở tay.");
  await userEvent.type(screen.getByLabelText("Họ tên"), "Trần Minh");
  await userEvent.type(screen.getByLabelText("Email"), "minh@example.com");
  await userEvent.click(screen.getByRole("checkbox", { name: /Tôi đồng ý/ }));
  await userEvent.click(screen.getByRole("button", { name: "Gửi yêu cầu" }));
}

/** The buyer is at /done of the old session, the seller reopens, the buyer goes back to the shop link and sends again. */
type Variant = "error" | "error_assessing" | "complete" | "assessing";

async function reopenAndSendAgain(variant: Variant) {
  const oldId = firstRound();
  const { router, qc } = renderRoutes(routes, "/done");
  await router.navigate("/done", { state: { captured: true, claimed: [{ product_name: "Áo thun cotton xanh", quantity: 1 }] } });
  await waitFor(() => expect(qc.getQueryData(buyerKeys.session)).toBeTruthy());
  if (variant !== "error") {
    // The cache holds what /done last polled for the old session.
    const status = variant === "error_assessing" ? "assessing" : variant;
    qc.setQueryData(buyerKeys.session, { ...(qc.getQueryData(buyerKeys.session) as BuyerSession), status });
  }
  transact((s, c) => reopen(s, c, SHOP, oldId));
  if (variant === "error" || variant === "error_assessing") {
    await qc.invalidateQueries({ queryKey: buyerKeys.session }); // (21) answers 410 session_expired
    expect(qc.getQueryState(buyerKeys.session)?.status).toBe("error");
  }
  const text = watchText();
  await router.navigate(`/s/${SHOP}`);
  await sendAgain();
  await waitFor(() => expect(router.state.location.pathname).not.toBe(`/s/${SHOP}`));
  return { router, qc, oldId, text };
}

describe("a request sent again after the seller reopened it, in the same tab", () => {
  it.each(["error", "error_assessing", "complete", "assessing"] as const)("the capture page shows the new session's intro (cache held: %s)", async (variant) => {
    const { router, oldId, text } = await reopenAndSendAgain(variant);
    expect(await screen.findByRole("button", { name: "Bật camera và bắt đầu" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/capture");
    expect(text.seen()).not.toContain(EXPIRED);
    expect(text.seen()).not.toContain(WAITING); // nor the wait of the old assessment
    const cookie = getBuyerCookie()!;
    expect(cookie.request_id).not.toBe(oldId);
    expect(getState().sessions[cookie.request_id]!.beats.every((b) => b.status === "pending")).toBe(true);
  });

  it("start calls (24) for the new session", async () => {
    const { oldId } = await reopenAndSendAgain("error");
    fireEvent.click(await screen.findByRole("button", { name: "Bật camera và bắt đầu" }));
    expect(await screen.findByTestId("beat-items")).toBeInTheDocument();
    const fresh = getState().sessions[getBuyerCookie()!.request_id]!;
    expect(fresh.request_id).not.toBe(oldId);
    expect(fresh.beats[0]!.status).toBe("issued");
    expect(getState().sessions[oldId]!.beats.every((b) => b.status === "pending")).toBe(true); // the old one was never touched
  });

});

/** The first round on ANOTHER order: the buyer sent line i1 of DH-7K2Q9M and holds its session cookie. */
function firstRoundOnAnotherOrder(): string {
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
  return out.requestId;
}

/**
 * Prod 03/12 (DH-ZC5H66): no reopen at all. A phone that captured once sends a request for a DIFFERENT order in the
 * same tab; the cache still holds the earlier session (as a 410 once it ran out, or as its last data).
 */
async function captureThenSendAnotherOrder(variant: Variant) {
  const oldId = firstRoundOnAnotherOrder();
  const { router, qc } = renderRoutes(routes, "/done");
  await router.navigate("/done", { state: { captured: true, claimed: [{ product_name: "Bình gốm", quantity: 1 }] } });
  await waitFor(() => expect(qc.getQueryData(buyerKeys.session)).toBeTruthy());
  if (variant !== "error") {
    const status = variant === "error_assessing" ? "assessing" : variant;
    qc.setQueryData(buyerKeys.session, { ...(qc.getQueryData(buyerKeys.session) as BuyerSession), status });
  }
  if (variant === "error" || variant === "error_assessing") {
    transact((s) => {
      s.sessions[oldId]!.expires_at = Date.now() - 1000; // the 30 minutes of the earlier session are over
    });
    await qc.invalidateQueries({ queryKey: buyerKeys.session }); // (21) answers 410 session_expired
    expect(qc.getQueryState(buyerKeys.session)?.status).toBe("error");
  }
  const text = watchText();
  await router.navigate(`/s/${SHOP}`);
  await sendAgain(); // DH-3P8XWA: another order, its first request
  await waitFor(() => expect(router.state.location.pathname).not.toBe(`/s/${SHOP}`));
  return { router, oldId, text };
}

describe("a request for another order, in a tab that captured before", () => {
  it.each(["error", "error_assessing", "complete", "assessing"] as const)("the capture page shows the new session's intro (cache held: %s)", async (variant) => {
    const { router, oldId, text } = await captureThenSendAnotherOrder(variant);
    expect(await screen.findByRole("button", { name: "Bật camera và bắt đầu" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/capture");
    expect(text.seen()).not.toContain(EXPIRED);
    expect(text.seen()).not.toContain(WAITING);
    const cookie = getBuyerCookie()!;
    expect(cookie.request_id).not.toBe(oldId);
    expect(getState().requests[cookie.request_id]!.order_code).toBe("DH-3P8XWA");
  });

  it("start calls (24) for the new session", async () => {
    const { oldId } = await captureThenSendAnotherOrder("error");
    fireEvent.click(await screen.findByRole("button", { name: "Bật camera và bắt đầu" }));
    expect(await screen.findByTestId("beat-items")).toBeInTheDocument();
    const fresh = getState().sessions[getBuyerCookie()!.request_id]!;
    expect(fresh.request_id).not.toBe(oldId);
    expect(fresh.beats[0]!.status).toBe("issued");
  });
});

describe("a session that really ran out", () => {
  it("still says so", async () => {
    const id = firstRound();
    transact((s) => {
      s.sessions[id]!.expires_at = Date.now() - 1000;
    });
    renderRoutes(routes, "/capture");
    expect(await screen.findByText(EXPIRED)).toBeInTheDocument();
  });
});
