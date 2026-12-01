import type { DecisionRequest } from "@refundguard/contracts/types";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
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

  it("sending emails the buyer one message built from the decisions, without the internal note", async () => {
    const id = brokenAndMissing();
    renderRoutes([{ path: "/seller/requests/:id", element: <VerdictPage /> }], `/seller/requests/${id}`);
    const card1 = await screen.findByTestId("item-card-i1");
    const card2 = screen.getByTestId("item-card-i2");
    await userEvent.click(within(card1).getByRole("button", { name: "Hoàn tiền" }));
    await userEvent.type(within(card1).getByLabelText("Ghi chú nội bộ"), "Khách quen");
    await userEvent.click(within(card2).getByRole("button", { name: "Yêu cầu thêm bằng chứng" }));
    const [l1, l2] = getState().requests[id]!.items;

    const preview = screen.getByTestId("decision-email-preview");
    expect(preview).toHaveTextContent("Email gửi người mua (minh@example.com)");
    await waitFor(() => expect(within(preview).getByTestId("decision-email-body")).toHaveTextContent("Gốm Lan Bát Tràng đã xem yêu cầu"));
    await userEvent.click(screen.getByRole("button", { name: "Gửi quyết định cho 2 sản phẩm" }));

    const notice = await screen.findByTestId("decision-email-sent");
    expect(notice).toHaveTextContent("Đã gửi email kết quả tới minh@example.com.");
    const outbox = getState().outbox ?? [];
    expect(outbox).toHaveLength(1);
    const mail = outbox[0]!;
    expect(mail).toMatchObject({ request_id: id, to: "minh@example.com", subject: "Kết quả yêu cầu hoàn hàng đơn DH-7K2Q9M" });
    expect(mail.body).toContain("Chào Minh,");
    expect(mail.body).toContain(`- ${l1!.product_name} (số lượng ${l1!.quantity}): Đồng ý hoàn tiền`);
    expect(mail.body).toContain(`- ${l2!.product_name} (số lượng ${l2!.quantity}): Shop cần thêm ảnh.`);
    expect(mail.body).not.toContain("Khách quen");
    expect(mail.body).not.toMatch(/điểm|Đáng tin|Nghi giả|tín hiệu/i);
    expect(within(notice).getByTestId("decision-email-body").textContent).toBe(mail.body);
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
