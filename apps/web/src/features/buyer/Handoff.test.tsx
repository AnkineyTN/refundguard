import { screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { buyerHandlers } from "@/mocks/handlers/buyer";
import { clearJar, getBuyerCookie, setBuyerCookie } from "@/mocks/jar";
import { resetStore, transact, updateSettings } from "@/mocks/store";
import { createRequest } from "@/mocks/store/request";
import { renderRoutes } from "@/test/render";
import { HandoffQr } from "./HandoffQr";
import HandoffRedeemPage from "./HandoffRedeemPage";

const server = setupServer(...buyerHandlers);
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
beforeEach(() => {
  resetStore();
  clearJar();
  updateSettings({ latency: "fast" });
});
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

function startOnDesktop() {
  const out = transact((s, c) =>
    createRequest(s, c, "k7m4q2xa", {
      order_code: "DH-7K2Q9M",
      product_id: "01KB2X9R4M7P3Q5S8T2V6W0YZA",
      buyer_name: "Minh",
      buyer_phone: "0987654321",
      complaint_text: "Bình bị mẻ miệng.",
      consent: true,
    }),
  );
  setBuyerCookie({ request_id: out.requestId, dev: out.dev });
  return out;
}

describe("handoff", () => {
  it("token removed from URL before the redeem request", async () => {
    startOnDesktop();
    const token = "A".repeat(43);
    let hashAtRequest: string | null = null;
    server.use(
      http.post("*/api/buyer/handoff/redeem", () => {
        hashAtRequest = window.location.hash;
        return HttpResponse.json({ error: { code: "handoff_invalid", message_vi: "Mã QR đã dùng hoặc hết hạn.", details: {} } }, { status: 410 });
      }),
    );
    window.history.replaceState(null, "", `/h#${token}`);
    renderRoutes([{ path: "/h", element: <HandoffRedeemPage /> }], "/h");
    expect(await screen.findByText(/Mã QR đã dùng hoặc hết hạn/)).toBeInTheDocument();
    expect(hashAtRequest).toBe("");
  });

  it("phone redeems, gets its own cookie and goes to /capture", async () => {
    startOnDesktop();
    const desktop = getBuyerCookie()!;
    const { createHandoff } = await import("@/mocks/store/handoff");
    const h = transact((s, c) => createHandoff(s, c, desktop.request_id, desktop.dev));
    window.history.replaceState(null, "", `/h#${h.handoff_url.split("#")[1]}`);
    const { router } = renderRoutes(
      [
        { path: "/h", element: <HandoffRedeemPage /> },
        { path: "/capture", element: <p>capture</p> },
      ],
      "/h",
    );
    await waitFor(() => expect(router.state.location.pathname).toBe("/capture"));
    expect(getBuyerCookie()!.dev).not.toBe(desktop.dev);
  });

  it("desktop QR shows the handoff link, then session_moved once the phone takes over", async () => {
    startOnDesktop();
    const desktop = getBuyerCookie()!;
    renderRoutes([{ path: "/", element: <HandoffQr reason="desktop" pollMs={50} /> }], "/");
    const link = await screen.findByTestId("handoff-url");
    const token = link.textContent!.split("#")[1]!;
    const { redeemHandoff } = await import("@/mocks/store/handoff");
    transact((s, c) => redeemHandoff(s, c, token));
    setBuyerCookie(desktop); // the desktop tab keeps its old cookie
    expect(await screen.findByText("Phiên chụp đã chuyển sang điện thoại khác.")).toBeInTheDocument();
  });
});
