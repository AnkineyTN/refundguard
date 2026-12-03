import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setupServer } from "msw/node";
import { useParams } from "react-router";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { sellerHandlers } from "@/mocks/handlers/seller";
import { clearJar, setSellerCookie } from "@/mocks/jar";
import { resetStore, transact, updateSettings } from "@/mocks/store";
import { createRequest } from "@/mocks/store/request";
import { settle } from "@/mocks/store/verdict";
import { renderRoutes } from "@/test/render";
import InboxPage from "./InboxPage";

const server = setupServer(...sellerHandlers);
let urls: string[] = [];
beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" });
  server.events.on("request:start", ({ request }) => {
    urls.push(request.url);
  });
});
beforeEach(() => {
  resetStore();
  clearJar();
  urls = [];
  updateSettings({ latency: "fast", scenario: "all_pass" });
  setSellerCookie({ shop_id: "k7m4q2xa" });
});
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

/** A buyer request on the first line of DH-7K2Q9M, already assessed. DH-TRIAL2 already has the seeded sample. */
function buyerRequest(): string {
  return transact((s, c) => {
    const { requestId } = createRequest(s, c, "k7m4q2xa", {
      order_code: "DH-7K2Q9M",
      buyer_name: "Minh",
      buyer_email: "minh@example.com",
      consent: true,
      items: [{ item_id: "i1", complaint_text: "Bình bị vỡ ở miệng." }],
    });
    const r = s.requests[requestId]!;
    r.status = "assessing";
    r.assess_ready_at = c.now;
    settle(s, c);
    return requestId;
  });
}

function Verdict() {
  return <p data-testid="verdict-route">{useParams().id}</p>;
}

const open = (path = "/seller/requests") =>
  renderRoutes(
    [
      { path: "/seller/requests", element: <InboxPage /> },
      { path: "/seller/requests/:id", element: <Verdict /> },
    ],
    path,
  );

const orderCards = () => screen.getAllByTestId(/^inbox-order-/).map((el) => el.dataset["testid"]!.replace("inbox-order-", ""));

describe("InboxPage (Yêu cầu hoàn hàng, by order)", () => {
  it("lists only the orders that have had a request, riskiest and newest first", async () => {
    buyerRequest();
    open();
    await screen.findByTestId("inbox-order-DH-7K2Q9M");
    // DH-3P8XWA and DH-CUP2X2 never had a request. Both open requests are trusted, so the newer one comes first.
    expect(orderCards()).toEqual(["DH-7K2Q9M", "DH-TRIAL2"]);
  });

  it("an order with no request shows the empty message", async () => {
    transact((s) => {
      s.orders.find((o) => o.order_code === "DH-TRIAL2")!.has_requests = false;
    });
    open();
    expect(await screen.findByText("Chưa có đơn nào có yêu cầu hoàn hàng.")).toBeInTheDocument();
  });

  it("each order carries the refund note of its lines; a line without a request has none", async () => {
    open();
    const trial = within(await screen.findByTestId("inbox-order-DH-TRIAL2"));
    const rows = trial.getAllByTestId("order-line-row");
    expect(rows[0]).toHaveTextContent("Bình gốm men lamSL: 1 · 850.000 ₫");
    expect(within(rows[0]!).getByTestId("quantity-tag")).toHaveTextContent("SL: 1");
    expect(rows[0]).toHaveTextContent(/Đáng tin|Cần thêm bằng chứng|Nghi giả|Chưa xác thực bằng ảnh|Đã có kết luận|Cần người xem/);
    expect(rows[1]!.textContent).toBe("Áo thun cotton xanhSL: 1 · 189.000 ₫");
    expect(rows[2]!.textContent).toBe("Tai nghe không dâySL: 1 · 650.000 ₫");
  });

  it("a label tab keeps the orders with at least one matching request", async () => {
    buyerRequest();
    open();
    await screen.findByTestId("inbox-order-DH-7K2Q9M");
    await userEvent.click(screen.getByRole("tab", { name: "Nghi giả" }));
    expect(await screen.findByText("Chưa có đơn nào có yêu cầu hoàn hàng.")).toBeInTheDocument();
    expect(screen.queryByTestId(/^inbox-order-/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Đáng tin" }));
    await waitFor(() => expect(orderCards()).toEqual(["DH-7K2Q9M", "DH-TRIAL2"]));
  });

  it("tapping an order asks for its submissions with order_code=, newest first; a submission opens the verdict page", async () => {
    const id = buyerRequest();
    const { router } = open();
    const card = within(await screen.findByTestId("inbox-order-DH-7K2Q9M"));
    expect(urls.some((u) => u.includes("order_code="))).toBe(false);
    await userEvent.click(card.getByRole("button", { name: "Đơn DH-7K2Q9M" }));
    const link = await screen.findByTestId(`submission-${id}`);
    expect(urls.some((u) => u.includes("/api/seller/requests") && u.includes("order_code=DH-7K2Q9M"))).toBe(true);
    expect(link).toHaveTextContent("Bình gốm men lamSL: 1");
    expect(link).not.toHaveTextContent("x1");
    expect(router.state.location.search).toBe("?order=DH-7K2Q9M");
    // The other order stays closed.
    expect(within(screen.getByTestId("inbox-order-DH-TRIAL2")).queryByTestId(/^submission-/)).not.toBeInTheDocument();
    await userEvent.click(link);
    expect(await screen.findByTestId("verdict-route")).toHaveTextContent(id);
  });

  it("the open order comes from the URL and a second tap closes it", async () => {
    open("/seller/requests?order=DH-TRIAL2");
    const card = within(await screen.findByTestId("inbox-order-DH-TRIAL2"));
    expect(await card.findAllByTestId(/^submission-/)).toHaveLength(1);
    await userEvent.click(card.getByRole("button", { name: "Đơn DH-TRIAL2" }));
    await waitFor(() => expect(card.queryByTestId(/^submission-/)).not.toBeInTheDocument());
  });
});

describe("InboxPage quick search (G1)", () => {
  const box = () => screen.getByRole("searchbox", { name: "Tìm theo mã đơn" });

  it("has a labelled search field with the placeholder", async () => {
    open();
    await screen.findByTestId("inbox-order-DH-TRIAL2");
    expect(box()).toHaveAttribute("type", "search");
    expect(box()).toHaveAttribute("placeholder", "Tìm theo mã đơn");
  });

  it("a part of the code, lower case and with spaces, leaves only the matching orders; clearing brings the list back", async () => {
    buyerRequest();
    open();
    await screen.findByTestId("inbox-order-DH-7K2Q9M");
    await userEvent.type(box(), "dh 7k2");
    expect(orderCards()).toEqual(["DH-7K2Q9M"]);
    await userEvent.clear(box());
    expect(orderCards()).toEqual(["DH-7K2Q9M", "DH-TRIAL2"]);
    await userEvent.type(box(), "trial");
    expect(orderCards()).toEqual(["DH-TRIAL2"]);
  });

  it("works on top of a label tab and keeps the text when the tab changes", async () => {
    buyerRequest();
    open();
    await screen.findByTestId("inbox-order-DH-7K2Q9M");
    await userEvent.type(box(), "7k2q");
    await userEvent.click(screen.getByRole("tab", { name: "Nghi giả" }));
    expect(box()).toHaveValue("7k2q");
    // No order has a suspected_fake request at all: the old empty text stays, not "Không tìm thấy".
    expect(await screen.findByText("Chưa có đơn nào có yêu cầu hoàn hàng.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Đáng tin" }));
    await waitFor(() => expect(orderCards()).toEqual(["DH-7K2Q9M"]));
    expect(box()).toHaveValue("7k2q");
  });

  it("no match says Không tìm thấy; clearing the box brings the list back", async () => {
    open();
    await screen.findByTestId("inbox-order-DH-TRIAL2");
    await userEvent.type(box(), "zzz");
    expect(screen.getByText("Không tìm thấy")).toBeInTheDocument();
    expect(screen.queryByText("Chưa có đơn nào có yêu cầu hoàn hàng.")).not.toBeInTheDocument();
    expect(screen.queryByTestId(/^inbox-order-/)).not.toBeInTheDocument();
    await userEvent.clear(box());
    expect(screen.queryByText("Không tìm thấy")).not.toBeInTheDocument();
    expect(orderCards()).toEqual(["DH-TRIAL2"]);
  });

  it("typing calls no API and adds no URL parameter", async () => {
    buyerRequest();
    const { router } = open();
    await screen.findByTestId("inbox-order-DH-7K2Q9M");
    const before = urls.length;
    await userEvent.type(box(), "7k2");
    expect(urls.length).toBe(before);
    expect(router.state.location.search).toBe("");
  });
});
