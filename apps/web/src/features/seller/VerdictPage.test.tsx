import type { DecisionRequest } from "@refundguard/contracts/types";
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
import { renderRoutes } from "@/test/render";
import VerdictPage from "./VerdictPage";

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

/** The user's case: line 1 "bị vỡ" (group a), line 2 "thiếu hàng" (group c), already assessed. */
function brokenAndMissing(): string {
  return transact((s, c) => {
    const { requestId } = createRequest(s, c, "k7m4q2xa", {
      order_code: "DH-7K2Q9M",
      buyer_name: "Minh",
      buyer_email: "minh@example.com",
      consent: true,
      items: [
        { item_id: "i1", complaint_text: "Bình bị vỡ ở miệng." },
        { item_id: "i2", complaint_text: "Shop giao thiếu hàng." },
      ],
    });
    const r = s.requests[requestId]!;
    r.status = "assessing";
    r.assess_ready_at = c.now;
    settle(s, c);
    return requestId;
  });
}

describe("VerdictPage", () => {
  it("lists every item, marks the group (c) one as no photo, and sends both decisions in one call", async () => {
    const id = brokenAndMissing();
    const calls: DecisionRequest[] = [];
    server.events.on("request:start", async ({ request }) => {
      if (request.url.endsWith("/decision")) calls.push((await request.clone().json()) as DecisionRequest);
    });
    renderRoutes([{ path: "/seller/requests/:id", element: <VerdictPage /> }], `/seller/requests/${id}`);

    const summary = await screen.findByTestId("item-summary");
    expect(within(summary).getAllByRole("listitem")).toHaveLength(2);
    expect(within(summary).getByText("Không cần chụp")).toBeInTheDocument();
    const card1 = screen.getByTestId("item-card-i1");
    const card2 = screen.getByTestId("item-card-i2");
    expect(within(card2).getByText("Không cần chụp")).toBeInTheDocument();
    expect(within(card2).getByText(/Shop giao thiếu hàng/)).toBeInTheDocument();

    await userEvent.click(within(card1).getByRole("button", { name: "Hoàn tiền" }));
    await userEvent.click(within(card2).getByRole("button", { name: "Từ chối" }));
    expect(screen.getByTestId("decision-chip-i1")).toHaveTextContent("· Hoàn tiền");
    expect(screen.getByTestId("decision-chip-i2")).toHaveTextContent("· Từ chối");
    await userEvent.click(screen.getByRole("button", { name: "Gửi quyết định cho 2 sản phẩm" }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Gửi" }));

    await waitFor(() => expect(within(card2).getByTestId("decided")).toHaveTextContent("Từ chối"));
    expect(within(card1).getByTestId("decided")).toHaveTextContent("Hoàn tiền");
    expect(calls).toEqual([
      {
        items: [
          { item_id: "i1", decision: "refund", note: null },
          { item_id: "i2", decision: "reject", note: null },
        ],
      },
    ]);
    expect(screen.queryByTestId("decision-bar")).not.toBeInTheDocument();
    expect(getState().requests[id]!.items.map((i) => i.decision?.decision)).toEqual(["refund", "reject"]);
  });

  it("each picked decision is a chip in the bar; its × unpicks only that product", async () => {
    const id = brokenAndMissing();
    renderRoutes([{ path: "/seller/requests/:id", element: <VerdictPage /> }], `/seller/requests/${id}`);
    const card1 = await screen.findByTestId("item-card-i1");
    const card2 = screen.getByTestId("item-card-i2");
    await userEvent.click(within(card1).getByRole("button", { name: "Hoàn tiền" }));
    await userEvent.click(within(card2).getByRole("button", { name: "Từ chối" }));
    const chip1 = screen.getByTestId("decision-chip-i1");
    const name1 = getState().requests[id]!.items[0]!.product_name;
    await userEvent.click(within(chip1).getByRole("button", { name: `Bỏ chọn ${name1}` }));
    expect(screen.queryByTestId("decision-chip-i1")).not.toBeInTheDocument();
    expect(screen.getByTestId("decision-chip-i2")).toBeInTheDocument();
    expect(within(card1).getByRole("button", { name: "Hoàn tiền" })).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByRole("button", { name: "Gửi quyết định cho 1 sản phẩm" })).toBeEnabled();
    await userEvent.click(screen.getByRole("button", { name: "Bỏ chọn tất cả" }));
    expect(screen.queryByTestId("decision-bar")).not.toBeInTheDocument();
  });

  it("the bar only says an email will go to the buyer; after sending, each line shows the server's email record", async () => {
    const id = brokenAndMissing();
    renderRoutes([{ path: "/seller/requests/:id", element: <VerdictPage /> }], `/seller/requests/${id}`);
    const card1 = await screen.findByTestId("item-card-i1");
    const card2 = screen.getByTestId("item-card-i2");
    await userEvent.click(within(card1).getByRole("button", { name: "Hoàn tiền" }));
    await userEvent.type(within(card1).getByLabelText("Ghi chú nội bộ"), "Khách quen");
    await userEvent.click(within(card2).getByRole("button", { name: "Yêu cầu thêm bằng chứng" }));

    const bar = screen.getByTestId("decision-bar");
    expect(within(bar).getByTestId("decision-email-note")).toHaveTextContent(
      "Hệ thống sẽ gửi email kết quả tới minh@example.com sau khi bạn gửi quyết định.",
    );
    expect(bar).not.toHaveTextContent(/Chào bạn|Tổng tiền hoàn/);
    await userEvent.click(screen.getByRole("button", { name: "Gửi quyết định cho 2 sản phẩm" }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Gửi" }));

    const status1 = await within(card1).findByTestId("email-status-i1");
    expect(status1).toHaveTextContent("Đã gửi email");
    const status2 = within(card2).getByTestId("email-status-i2");
    expect(status2).toHaveTextContent("Đã gửi email");
    const emails = getState().requests[id]!.emails!;
    expect(emails).toHaveLength(1);
    expect(emails[0]).toMatchObject({ email_id: `${id}-1`, item_ids: ["i1", "i2"], status: "sent", error_vi: null });

    // Opening the state shows the subject and the text the server wrote: no order code, buyer name or internal note.
    await userEvent.click(within(status1).getByText("Đã gửi email"));
    expect(status1).toHaveTextContent("Gốm Lan Bát Tràng đã xử lý yêu cầu hoàn hàng của bạn");
    const body = within(status1).getByTestId("email-body");
    expect(body.textContent).toBe(emails[0]!.body_text);
    expect(body.textContent).toMatch(/^Chào bạn,/);
    expect(status1).not.toHaveTextContent(/DH-7K2Q9M|Minh|Khách quen|minh@example\.com/);
    expect(screen.queryByTestId("decision-email-note")).not.toBeInTheDocument();

    // One email for both products: each card says it is shared and marks its own paragraph.
    const [l1, l2] = getState().requests[id]!.items;
    expect(within(status1).getByTestId("email-shared")).toHaveTextContent("(chung cho 2 sản phẩm)");
    expect(within(status1).getByTestId("email-own-paragraph")).toHaveTextContent(new RegExp(`^${l1!.product_name} \\(số lượng ${l1!.quantity}\\): shop đồng ý hoàn tiền`));
    await userEvent.click(within(status2).getByText("Đã gửi email"));
    expect(within(status2).getByTestId("email-own-paragraph")).toHaveTextContent(new RegExp(`^${l2!.product_name}: shop cần thêm ảnh`));
  });

  it("the email state survives a reload of the page (it is read from endpoint 14, not kept in the page)", async () => {
    const id = brokenAndMissing();
    const first = renderRoutes([{ path: "/seller/requests/:id", element: <VerdictPage /> }], `/seller/requests/${id}`);
    const card1 = await screen.findByTestId("item-card-i1");
    await userEvent.click(within(card1).getByRole("button", { name: "Từ chối" }));
    await userEvent.click(screen.getByRole("button", { name: "Gửi quyết định cho 1 sản phẩm" }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Gửi" }));
    await within(card1).findByTestId("email-status-i1");
    first.unmount();

    renderRoutes([{ path: "/seller/requests/:id", element: <VerdictPage /> }], `/seller/requests/${id}`);
    const again = await screen.findByTestId("item-card-i1");
    expect(within(again).getByTestId("email-status-i1")).toHaveTextContent("Đã gửi email");
    expect(within(screen.getByTestId("item-card-i2")).queryByTestId("email-status-i2")).not.toBeInTheDocument();
  });

  it("a failed email shows 'Chưa gửi được email' with its reason, and the text stays readable", async () => {
    updateSettings({ emailOutcome: "failed" });
    const id = brokenAndMissing();
    renderRoutes([{ path: "/seller/requests/:id", element: <VerdictPage /> }], `/seller/requests/${id}`);
    const card1 = await screen.findByTestId("item-card-i1");
    await userEvent.click(within(card1).getByRole("button", { name: "Hoàn tiền" }));
    await userEvent.click(screen.getByRole("button", { name: "Gửi quyết định cho 1 sản phẩm" }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Gửi" }));
    const status = await within(card1).findByTestId("email-status-i1");
    expect(within(status).getByText(/^Chưa gửi được email/).textContent).toBe("Chưa gửi được email. Nội dung vẫn lưu ở đây.");
    expect(within(status).getByTestId("email-body")).toHaveTextContent(/shop đồng ý hoàn tiền/);
    const log = getState().requests[id]!.log.map((l) => [l.actor, l.action, l.detail_vi]);
    expect(log).toContainEqual(["system", "email_failed", "Chưa gửi được email quyết định cho 1 sản phẩm."]);
  });

  it("choosing 'Yêu cầu thêm bằng chứng' says the product will be opened again; once decided it says the buyer can send it again", async () => {
    const id = brokenAndMissing();
    renderRoutes([{ path: "/seller/requests/:id", element: <VerdictPage /> }], `/seller/requests/${id}`);
    const card1 = await screen.findByTestId("item-card-i1");
    const card2 = screen.getByTestId("item-card-i2");
    expect(within(card1).queryByTestId("reopen-note")).not.toBeInTheDocument();
    await userEvent.click(within(card1).getByRole("button", { name: "Hoàn tiền" }));
    expect(within(card1).queryByTestId("reopen-note")).not.toBeInTheDocument();
    await userEvent.click(within(card2).getByRole("button", { name: "Yêu cầu thêm bằng chứng" }));
    expect(within(card2).getByTestId("reopen-note")).toHaveTextContent("Sản phẩm này sẽ được mở lại để người mua gửi yêu cầu mới và chụp lại.");
    expect(within(card1).queryByTestId("reopen-note")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Gửi quyết định cho 2 sản phẩm" }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Gửi" }));

    await waitFor(() => expect(within(card2).getByTestId("decided")).toHaveTextContent("Yêu cầu thêm bằng chứng"));
    expect(within(card2).getByTestId("reopened-note")).toHaveTextContent("Người mua đã gửi lại được sản phẩm này. Email gửi người mua có kèm link shop.");
    expect(within(card1).queryByTestId("reopened-note")).not.toBeInTheDocument();
    expect(within(card2).queryByTestId("reopen-note")).not.toBeInTheDocument();
    // The request stays as it was: the other product keeps its decision and nothing reopened the whole request.
    expect(getState().requests[id]!.status).toBe("ready");
  });

  it("each line shows the newest email that holds it: a second round only changes the lines it decides", async () => {
    const id = brokenAndMissing();
    renderRoutes([{ path: "/seller/requests/:id", element: <VerdictPage /> }], `/seller/requests/${id}`);
    const card1 = await screen.findByTestId("item-card-i1");
    const card2 = screen.getByTestId("item-card-i2");
    await userEvent.click(within(card1).getByRole("button", { name: "Hoàn tiền" }));
    await userEvent.click(screen.getByRole("button", { name: "Gửi quyết định cho 1 sản phẩm" }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Gửi" }));
    await within(card1).findByTestId("email-status-i1");
    expect(within(card2).queryByTestId("email-status-i2")).not.toBeInTheDocument();

    updateSettings({ emailOutcome: "not_sent" });
    await userEvent.click(within(card2).getByRole("button", { name: "Từ chối" }));
    await userEvent.click(screen.getByRole("button", { name: "Gửi quyết định cho 1 sản phẩm" }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Gửi" }));
    await waitFor(() => expect(within(card2).getByTestId("email-status-i2")).toHaveTextContent("Chế độ thử: email không được gửi."));
    expect(within(card1).getByTestId("email-status-i1")).toHaveTextContent("Đã gửi email");
    const emails = getState().requests[id]!.emails!;
    expect(emails.map((e) => [e.email_id, e.item_ids, e.status])).toEqual([
      [`${id}-1`, ["i1"], "sent"],
      [`${id}-2`, ["i2"], "not_sent"],
    ]);
    expect(emails[1]!.subject).toBe("Gốm Lan Bát Tràng đã xử lý yêu cầu hoàn hàng của bạn");
  });

  describe("an item is decided once (F5)", () => {
    const route = (id: string) => renderRoutes([{ path: "/seller/requests/:id", element: <VerdictPage /> }], `/seller/requests/${id}`);
    const NAMES = ["Hoàn tiền", "Từ chối", "Yêu cầu thêm bằng chứng"];

    it("a decided item has no three buttons and no note; it shows the decision, its email and, for more evidence, the note about the buyer", async () => {
      const id = brokenAndMissing();
      route(id);
      const card1 = await screen.findByTestId("item-card-i1");
      const card2 = screen.getByTestId("item-card-i2");
      await userEvent.click(within(card1).getByRole("button", { name: "Hoàn tiền" }));
      await userEvent.click(within(card2).getByRole("button", { name: "Yêu cầu thêm bằng chứng" }));
      await userEvent.click(screen.getByRole("button", { name: "Gửi quyết định cho 2 sản phẩm" }));
      await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Gửi" }));

      await waitFor(() => expect(within(card1).getByTestId("decided")).toHaveTextContent(/^Đã quyết định: Hoàn tiền lúc /));
      for (const [card, itemId] of [[card1, "i1"], [card2, "i2"]] as const) {
        for (const name of NAMES) expect(within(card).queryByRole("button", { name })).not.toBeInTheDocument();
        expect(within(card).queryByLabelText("Ghi chú nội bộ")).not.toBeInTheDocument();
        expect(within(card).getByTestId(`email-status-${itemId}`)).toHaveTextContent("Đã gửi email");
      }
      expect(within(card2).getByTestId("reopened-note")).toHaveTextContent("Người mua đã gửi lại được sản phẩm này.");
      expect(screen.queryByTestId("decision-bar")).not.toBeInTheDocument();
    });

    it("an undecided item next to a decided one still has its buttons", async () => {
      const id = brokenAndMissing();
      transact((s, c) => {
        s.requests[id]!.items[0]!.decision = { decision: "reject", note: null, decided_at: new Date(c.now).toISOString() };
      });
      route(id);
      const card1 = await screen.findByTestId("item-card-i1");
      const card2 = screen.getByTestId("item-card-i2");
      for (const name of NAMES) {
        expect(within(card1).queryByRole("button", { name })).not.toBeInTheDocument();
        expect(within(card2).getByRole("button", { name })).toBeEnabled();
      }
    });

    it("'Gửi quyết định' only opens the box; nothing is sent until 'Gửi', and 'Quay lại' sends nothing and keeps the picks", async () => {
      const id = brokenAndMissing();
      const calls: string[] = [];
      server.events.on("request:start", ({ request }) => {
        if (request.method === "POST" && request.url.endsWith("/decision")) calls.push(request.url);
      });
      route(id);
      const card1 = await screen.findByTestId("item-card-i1");
      await userEvent.click(within(card1).getByRole("button", { name: "Từ chối" }));
      await userEvent.type(within(card1).getByLabelText("Ghi chú nội bộ"), "Giữ ghi chú");
      await userEvent.click(screen.getByRole("button", { name: "Gửi quyết định cho 1 sản phẩm" }));

      const box = await screen.findByRole("dialog");
      expect(within(box).getByText("Quyết định sẽ được gửi email cho người mua và không thay đổi được.")).toBeInTheDocument();
      expect(within(box).getByRole("button", { name: "Quay lại" })).toHaveFocus();
      expect(within(box).getByTestId("confirm-decision-list")).toHaveTextContent("Từ chối");
      expect(calls).toHaveLength(0);

      await userEvent.click(within(box).getByRole("button", { name: "Quay lại" }));
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
      expect(calls).toHaveLength(0);
      expect(getState().requests[id]!.items[0]!.decision).toBeNull();
      expect(within(card1).getByLabelText("Ghi chú nội bộ")).toHaveValue("Giữ ghi chú");
      expect(screen.getByTestId("decision-chip-i1")).toBeInTheDocument();

      await userEvent.click(screen.getByRole("button", { name: "Gửi quyết định cho 1 sản phẩm" }));
      await screen.findByRole("dialog");
      await userEvent.keyboard("{Escape}");
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
      expect(calls).toHaveLength(0);

      await userEvent.click(screen.getByRole("button", { name: "Gửi quyết định cho 1 sản phẩm" }));
      await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Gửi" }));
      await waitFor(() => expect(within(card1).getByTestId("decided")).toHaveTextContent("Từ chối"));
      expect(calls).toHaveLength(1);
    });

    it("409 already_decided: reads the request again, says it with the server's words, hides the decided item's buttons and keeps the other note", async () => {
      const id = brokenAndMissing();
      server.use(
        http.post("*/api/seller/requests/:id/decision", () => {
          // Another call decided line 1 first.
          transact((s, c) => {
            s.requests[id]!.items[0]!.decision = { decision: "refund", note: null, decided_at: new Date(c.now).toISOString() };
          });
          return HttpResponse.json({ error: { code: "already_decided", message_vi: "Sản phẩm này đã có quyết định. Muốn đổi, hãy mở lại yêu cầu.", details: {} } }, { status: 409 });
        }),
      );
      route(id);
      const card1 = await screen.findByTestId("item-card-i1");
      const card2 = screen.getByTestId("item-card-i2");
      await userEvent.click(within(card1).getByRole("button", { name: "Từ chối" }));
      await userEvent.click(within(card2).getByRole("button", { name: "Từ chối" }));
      await userEvent.type(within(card2).getByLabelText("Ghi chú nội bộ"), "Ghi chú dòng 2");
      await userEvent.click(screen.getByRole("button", { name: "Gửi quyết định cho 2 sản phẩm" }));
      await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Gửi" }));

      expect(await screen.findByTestId("already-decided-alert")).toHaveTextContent("Sản phẩm này đã có quyết định. Muốn đổi, hãy mở lại yêu cầu.");
      await waitFor(() => expect(within(card1).getByTestId("decided")).toHaveTextContent("Hoàn tiền"));
      for (const name of NAMES) expect(within(card1).queryByRole("button", { name })).not.toBeInTheDocument();
      expect(within(card2).getByLabelText("Ghi chú nội bộ")).toHaveValue("Ghi chú dòng 2");
      expect(screen.queryByTestId("decision-chip-i1")).not.toBeInTheDocument();
      expect(screen.getByTestId("decision-chip-i2")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Gửi quyết định cho 1 sản phẩm" })).toBeEnabled();
    });

    it("'Mở lại yêu cầu' stays", async () => {
      const id = brokenAndMissing();
      route(id);
      await screen.findByTestId("item-card-i1");
      expect(screen.getByRole("button", { name: "Mở lại yêu cầu" })).toBeEnabled();
    });
  });

  it("names a product without its quantity; the card shows the quantity apart and the refund value of the whole line", async () => {
    const id = transact((s, c) => {
      const { requestId } = createRequest(s, c, "k7m4q2xa", {
        order_code: "DH-CUP2X2",
        buyer_name: "Minh",
        buyer_email: "minh@example.com",
        consent: true,
        items: [{ item_id: "i1", complaint_text: "Cốc bị nứt ở quai." }],
      });
      const r = s.requests[requestId]!;
      r.status = "assessing";
      r.assess_ready_at = c.now;
      settle(s, c);
      return requestId;
    });
    renderRoutes([{ path: "/seller/requests/:id", element: <VerdictPage /> }], `/seller/requests/${id}`);
    const summary = await screen.findByTestId("item-summary");
    expect(screen.getByText("Yêu cầu này gồm 1 sản phẩm:")).toBeInTheDocument();
    expect(within(summary).getByText("Cốc gốm men lam")).toBeInTheDocument();
    expect(summary).not.toHaveTextContent(/x2|₫|SL/);
    const card = screen.getByTestId("item-card-i1");
    expect(within(card).getByRole("heading", { name: /Cốc gốm men lam/ })).not.toHaveTextContent("x2");
    expect(within(card).getByTestId("refund-value")).toHaveTextContent("Số lượng: 2 · Giá trị hoàn: 240.000 ₫ (120.000 ₫ / chiếc)");
    expect(screen.getByRole("link", { name: "← Hộp yêu cầu" })).toHaveAttribute("href", "/seller/requests?order=DH-CUP2X2");
  });
});
