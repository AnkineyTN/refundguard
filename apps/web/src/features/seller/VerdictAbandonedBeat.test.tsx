import type { DecisionRequest, RequestDetail } from "@refundguard/contracts/types";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { clearJar, setSellerCookie } from "@/mocks/jar";
import { getState, resetStore, transact, updateSettings } from "@/mocks/store";
import { createRequest } from "@/mocks/store/request";
import { renderRoutes } from "@/test/render";
import VerdictPage from "./VerdictPage";
import trusted from "../../../../../contracts/examples/valid/request_detail.trusted.json";
import { sellerHandlers } from "@/mocks/handlers/seller";
import { decide } from "@/mocks/store/inbox";

/**
 * F1: the buyer lets beat 3 run out (two `late` attempts), the beat fails and the assessment gives the line the label
 * "Cần thêm bằng chứng" (the `challenge_failed` hard rule stops the extra beat). The seller must find the three
 * buttons on the verdict page whatever status that request is in, as long as it holds a verdict and is not reopened.
 */
const server = setupServer(...sellerHandlers);
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
beforeEach(() => {
  resetStore();
  clearJar();
  updateSettings({ latency: "fast", scenario: "all_pass" });
  setSellerCookie({ shop_id: "k7m4q2xa" });
});
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const base = trusted as unknown as RequestDetail;
const ID = base.request_id;

/** What endpoint 14 returns for that request: one line, label need_more_evidence, beat 3 failed after two late tries. */
function abandoned(status: RequestDetail["status"]): RequestDetail {
  const line = base.items[0]!;
  const lateAttempt = (attempt: number) => ({
    attempt,
    instruction_vi: "Xoay sản phẩm sang phải để thấy mặt bên.",
    outcome: "late" as const,
    hint_vi: "Đã quá thời gian của nhịp này.",
    frames: [],
    issued_at: "2026-11-29T08:00:00Z",
    completed_at: "2026-11-29T08:00:26Z",
  });
  const lastBeat = { index: 3, role: "rotate" as const, template_id: "rotate_view", item_ids: [line.item_id], status: "failed" as const, attempts: [lateAttempt(1), lateAttempt(2)] };
  return {
    ...base,
    status,
    label: "need_more_evidence",
    trust_score: 55,
    items: [
      {
        ...line,
        label: "need_more_evidence",
        trust_score: 55,
        decision: null,
        verdict: { ...line.verdict!, label: "need_more_evidence", trust_score: 55, suggested_action: "request_more_evidence" },
      },
    ],
    capture: [...base.capture.slice(0, 2), lastBeat] as RequestDetail["capture"],
    emails: [],
  };
}

function serve(detail: RequestDetail, onDecision?: (body: DecisionRequest) => void) {
  server.use(
    http.get("*/api/seller/requests/:id", () => HttpResponse.json(detail)),
    http.post("*/api/seller/requests/:id/decision", async ({ request }) => {
      const body = (await request.json()) as DecisionRequest;
      onDecision?.(body);
      return HttpResponse.json({ ...detail, items: detail.items.map((i) => ({ ...i, decision: { decision: body.items[0]!.decision, note: null, decided_at: "2026-11-29T09:00:00Z" } })) });
    }),
  );
}

const renderVerdict = () => renderRoutes([{ path: "/seller/requests/:id", element: <VerdictPage /> }], `/seller/requests/${ID}`);
const buttons = (card: HTMLElement) => ["Hoàn tiền", "Từ chối", "Yêu cầu thêm bằng chứng"].map((name) => within(card).queryByRole("button", { name }));

describe("VerdictPage when the buyer let the last beat run out (F1)", () => {
  it.each(["ready", "awaiting_extra", "needs_human"] as const)("has the three buttons when the request is %s, and sends the decision", async (status) => {
    const sent: DecisionRequest[] = [];
    serve(abandoned(status), (b) => sent.push(b));
    renderVerdict();
    const card = await screen.findByTestId("item-card-i1");
    expect(within(screen.getByTestId("item-summary")).getByText(/Cần thêm bằng chứng/)).toBeInTheDocument();
    expect(buttons(card).every((b) => b !== null)).toBe(true);
    await userEvent.click(within(card).getByRole("button", { name: "Từ chối" }));
    await userEvent.click(screen.getByRole("button", { name: "Gửi quyết định cho 1 sản phẩm" }));
    await waitFor(() => expect(within(card).getByTestId("decided")).toHaveTextContent("Từ chối"));
    expect(sent).toEqual([{ items: [{ item_id: "i1", decision: "reject", note: null }] }]);
  });

  it("has the three buttons when the capture ran out after the verdict, with a line that says what the seller decides on", async () => {
    const sent: DecisionRequest[] = [];
    serve(abandoned("capture_expired"), (b) => sent.push(b));
    renderVerdict();
    const card = await screen.findByTestId("item-card-i1");
    expect(buttons(card).every((b) => b !== null)).toBe(true);
    expect(within(card).getByTestId("expired-note")).toHaveTextContent("Người mua chưa chụp xong. Bạn vẫn quyết định được dựa trên các nhịp đã chụp.");
    await userEvent.click(within(card).getByRole("button", { name: "Hoàn tiền" }));
    await userEvent.click(screen.getByRole("button", { name: "Gửi quyết định cho 1 sản phẩm" }));
    await waitFor(() => expect(within(card).getByTestId("decided")).toHaveTextContent("Hoàn tiền"));
    expect(sent).toHaveLength(1);
  });

  it("a reopened request, and one still being captured, keep no buttons", async () => {
    for (const status of ["reopened", "capturing"] as const) {
      serve(abandoned(status));
      const { unmount } = renderVerdict();
      const card = await screen.findByTestId("item-card-i1");
      expect(buttons(card).every((b) => b === null)).toBe(true);
      unmount();
    }
  });

  it("an expired request that never got a verdict says so and points to reopening; it has no buttons", async () => {
    const detail = abandoned("capture_expired");
    serve({ ...detail, label: null, trust_score: null, items: detail.items.map((i) => ({ ...i, label: null, trust_score: null, verdict: null })) });
    renderVerdict();
    const card = await screen.findByTestId("item-card-i1");
    expect(buttons(card).every((b) => b === null)).toBe(true);
    expect(within(card).getByTestId("no-verdict-note")).toHaveTextContent("Người mua chưa chụp xong nên chưa có kết luận. Bạn có thể mở lại yêu cầu để người mua chụp lại.");
  });
});

describe("the mock decides in the same statuses as the API (F1)", () => {
  function expired(withVerdict: boolean): string {
    return transact((s, c) => {
      const { requestId } = createRequest(s, c, "k7m4q2xa", {
        order_code: "DH-7K2Q9M",
        buyer_name: "Minh",
        buyer_email: "minh@example.com",
        consent: true,
        items: [{ item_id: "i1", complaint_text: "Bình bị mẻ ở miệng bình." }],
      });
      const r = s.requests[requestId]!;
      r.status = "capture_expired";
      if (withVerdict) {
        r.items[0]!.label = "need_more_evidence";
        r.items[0]!.trust_score = 55;
        r.items[0]!.verdict = { ...trusted.items[0]!.verdict, item_id: "i1" } as never;
      }
      return requestId;
    });
  }
  const body: DecisionRequest = { items: [{ item_id: "i1", decision: "refund", note: null }] };

  it("capture_expired with a verdict takes a decision and keeps its status", () => {
    const id = expired(true);
    const result = transact((s, c) => decide(s, c, "k7m4q2xa", id, body));
    expect(result.items[0]!.decision?.decision).toBe("refund");
    expect(getState().requests[id]!.status).toBe("capture_expired");
  });

  it("capture_expired without a verdict is 409 invalid_state", () => {
    const id = expired(false);
    expect(() => transact((s, c) => decide(s, c, "k7m4q2xa", id, body))).toThrow("409 invalid_state");
  });
});
