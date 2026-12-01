import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { sellerHandlers } from "@/mocks/handlers/seller";
import { clearJar, setSellerCookie } from "@/mocks/jar";
import { getState, resetStore, transact, updateSettings } from "@/mocks/store";
import { createRequest } from "@/mocks/store/request";
import { settle } from "@/mocks/store/verdict";
import { detailRefetchMs } from "@/queries/seller";
import { renderRoutes } from "@/test/render";
import VerdictPage from "./VerdictPage";

const server = setupServer(...sellerHandlers);
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
beforeEach(() => {
  resetStore();
  clearJar();
  updateSettings({ latency: "fast", scenario: "extra_beat" });
  setSellerCookie({ shop_id: "k7m4q2xa" });
});
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

/** A one-item request whose first verdict is need_more_evidence and that waits for one extra beat (P1). */
function awaitingExtra(): string {
  return transact((s, c) => {
    const { requestId } = createRequest(s, c, "k7m4q2xa", {
      order_code: "DH-7K2Q9M",
      buyer_name: "Minh",
      buyer_email: "minh@example.com",
      consent: true,
      items: [{ item_id: "i1", complaint_text: "Bình bị mẻ ở miệng bình." }],
    });
    const r = s.requests[requestId]!;
    r.status = "assessing";
    r.assess_ready_at = c.now;
    settle(s, c);
    return requestId;
  });
}

const renderVerdict = (id: string) => renderRoutes([{ path: "/seller/requests/:id", element: <VerdictPage /> }], `/seller/requests/${id}`);

describe("VerdictPage while awaiting_extra (P1)", () => {
  it("shows the verdict like ready, the banner with its countdown, the extra beat line, and keeps the decision open", async () => {
    const id = awaitingExtra();
    expect(getState().requests[id]!.status).toBe("awaiting_extra");
    renderVerdict(id);

    const banner = await screen.findByTestId("awaiting-extra-banner");
    expect(banner).toHaveTextContent(/Đang chờ người mua chụp thêm · còn lại (09:5\d|10:00)/);
    expect(screen.queryByText("Đang thẩm định… trang tự cập nhật.")).not.toBeInTheDocument();
    const card = screen.getByTestId("item-card-i1");
    expect(within(card).getByTestId("extra-beat-line")).toHaveTextContent("Đã mời chụp thêm để làm rõ: Vết hỏng nhất quán · Đang chờ");
    expect(within(screen.getByTestId("item-summary")).getByText(/Cần thêm bằng chứng/)).toBeInTheDocument();
    expect(within(card).getByTestId("extra-cancel-note")).toHaveTextContent("Quyết định bây giờ sẽ hủy nhịp chụp thêm");
    expect(screen.getByText(/mời người mua chụp thêm 1 nhịp/)).toBeInTheDocument();

    await userEvent.click(within(card).getByRole("button", { name: "Hoàn tiền" }));
    await userEvent.click(screen.getByRole("button", { name: "Gửi quyết định cho 1 món" }));

    await waitFor(() => expect(within(card).getByTestId("decided")).toHaveTextContent("Hoàn tiền"));
    expect(screen.queryByTestId("awaiting-extra-banner")).not.toBeInTheDocument();
    expect(within(card).getByTestId("extra-beat-line")).toHaveTextContent("Đã hủy vì bạn đã quyết định");
    expect(within(card).queryByTestId("extra-cancel-note")).not.toBeInTheDocument();
    expect(getState().requests[id]!.status).toBe("ready");
  });

  it("on 409 invalid_state it reads the request again, says to decide later, and keeps the note", async () => {
    const id = awaitingExtra();
    let detailReads = 0;
    server.events.on("request:start", ({ request }) => {
      if (request.method === "GET" && request.url.endsWith(`/api/seller/requests/${id}`)) detailReads++;
    });
    server.use(
      http.post("*/api/seller/requests/:id/decision", () =>
        HttpResponse.json({ error: { code: "invalid_state", message_vi: "Yêu cầu chưa có kết luận để quyết định.", details: {} } }, { status: 409 }),
      ),
    );
    renderVerdict(id);
    const card = await screen.findByTestId("item-card-i1");
    await userEvent.click(within(card).getByRole("button", { name: "Từ chối" }));
    await userEvent.type(within(card).getByLabelText("Ghi chú nội bộ"), "Ảnh chưa rõ");
    const before = detailReads;
    await userEvent.click(screen.getByRole("button", { name: "Gửi quyết định cho 1 món" }));

    expect(await screen.findByText("Đang thẩm định lại, vui lòng quyết định sau")).toBeInTheDocument();
    expect(within(card).getByLabelText("Ghi chú nội bộ")).toHaveValue("Ảnh chưa rõ");
    await waitFor(() => expect(detailReads).toBeGreaterThan(before));
  });

  it("reads endpoint 14 every 5 s while awaiting_extra and every 2 s while assessing", () => {
    expect(detailRefetchMs("awaiting_extra")).toBe(5000);
    expect(detailRefetchMs("assessing")).toBe(2000);
    expect(detailRefetchMs("ready")).toBe(false);
  });

  it("a request without the P1 fields (old server) still shows as before", async () => {
    updateSettings({ scenario: "all_pass" });
    const id = awaitingExtra();
    renderVerdict(id);
    const card = await screen.findByTestId("item-card-i1");
    expect(within(card).queryByTestId("extra-beat-line")).not.toBeInTheDocument();
    expect(screen.queryByTestId("awaiting-extra-banner")).not.toBeInTheDocument();
    expect(within(card).getByRole("button", { name: "Hoàn tiền" })).toBeEnabled();
  });

  it("names the extra image and the extra beat 'Chụp thêm' once the line is reassessed", async () => {
    const id = awaitingExtra();
    transact((s, c) => {
      const r = s.requests[id]!;
      const beat = s.sessions[id]!.beats.at(-1)!;
      beat.status = "passed";
      beat.attempts.push({
        attempt: 1,
        params: { rotate: "left" },
        instruction_vi: "Nghiêng bình sang trái.",
        issued_at: c.now,
        deadline_at: c.now + 20_000,
        outcome: "pass",
        hint_vi: null,
        frame_keys: [],
        capture_meta: null,
        completed_at: c.now,
      });
      r.items[0]!.extra!.status = "done";
      r.status = "assessing";
      r.reassess = true;
      r.assess_ready_at = c.now;
      settle(s, c);
    });
    renderVerdict(id);
    const card = await screen.findByTestId("item-card-i1");
    expect(within(card).getByText("Chụp thêm")).toBeInTheDocument();
    expect(within(card).getByTestId("extra-beat-line")).toHaveTextContent("Đã chụp");
    expect(screen.getByText(/Nhịp 4 · Chụp thêm/)).toBeInTheDocument();
  });
});
