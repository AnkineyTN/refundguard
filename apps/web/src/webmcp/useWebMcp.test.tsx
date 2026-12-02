import { QueryClient } from "@tanstack/react-query";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import SellerLayout from "@/features/seller/SellerLayout";
import { sellerHandlers } from "@/mocks/handlers/seller";
import { clearJar, setSellerCookie } from "@/mocks/jar";
import { getState, resetStore, updateSettings } from "@/mocks/store";
import { renderRoutes } from "@/test/render";
import { isConfirmPending, requestConfirm } from "./confirm";
import { createTools } from "./tools";

const server = setupServer(...sellerHandlers);
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
beforeEach(() => {
  resetStore();
  clearJar();
  updateSettings({ latency: "fast", scenario: "all_pass", emailOutcome: "sent" });
  setSellerCookie({ shop_id: "k7m4q2xa" });
});
afterEach(() => {
  server.resetHandlers();
  vi.restoreAllMocks();
  Reflect.deleteProperty(document, "modelContext");
});
afterAll(() => server.close());

const REQUEST_ID = "01KB30B4C6D8E0F2G4H6J8K0M2"; // the seeded sample request, line i1, status ready
const VASE = "01KB2X9R4M7P3Q5S8T2V6W0YZA";

const renderConsole = (path = "/seller/requests") =>
  renderRoutes(
    [
      { path: "/seller/login", element: <p>trang đăng nhập</p> },
      {
        path: "/seller",
        element: <SellerLayout />,
        children: [
          { path: "requests", element: <p>hộp yêu cầu</p> },
          { path: "requests/:id", element: <p>trang kết luận</p> },
          { path: "orders", element: <p>đơn hàng</p> },
        ],
      },
      { path: "/s/:shopId", element: <p>trang người mua</p> },
    ],
    path,
  );

/** A browser with WebMCP: the page registers its tools here. */
function installModelContext() {
  const registerTool = vi.fn();
  Object.defineProperty(document, "modelContext", { value: { registerTool }, configurable: true });
  return registerTool;
}

async function mountWithTools() {
  const registerTool = installModelContext();
  const view = renderConsole();
  await screen.findByText("hộp yêu cầu");
  await waitFor(() => expect(registerTool).toHaveBeenCalledTimes(8));
  const calls = registerTool.mock.calls as [WebMcpTool, { signal: AbortSignal }][];
  const tools = new Map(calls.map(([t]) => [t.name, t]));
  const signal = calls[0]![1].signal;
  const call = async (name: string, input: unknown, callSignal: AbortSignal = new AbortController().signal): Promise<Record<string, any>> => // eslint-disable-line @typescript-eslint/no-explicit-any
    JSON.parse(await tools.get(name)!.execute(input, { signal: callSignal }));
  /** Starts a tool that asks the seller; returns its pending result. */
  const start = call;
  return { ...view, registerTool, tools, signal, call, start };
}

const dialog = () => screen.findByRole("dialog");
const posts = (spy: { mock: { calls: unknown[][] } }, part: string) =>
  spy.mock.calls.filter(([url, init]) => String(url).includes(part) && (init as RequestInit | undefined)?.method === "POST");

describe("registration (docs/17 section 2)", () => {
  it("registers exactly the 8 tools, with the right hints, once the seller is signed in", async () => {
    const { tools, registerTool } = await mountWithTools();
    expect([...tools.keys()].sort()).toEqual(
      ["create_order", "create_trial_order", "get_shop_link", "list_orders", "list_products", "list_requests", "open_request", "set_decision"].sort(),
    );
    for (const name of ["list_requests", "list_orders", "list_products", "get_shop_link", "open_request"]) {
      expect(tools.get(name)!.annotations?.readOnlyHint).toBe(true);
      expect(tools.get(name)!.annotations?.consequentialHint).toBeUndefined();
    }
    for (const name of ["set_decision", "create_order", "create_trial_order"]) {
      expect(tools.get(name)!.annotations?.consequentialHint).toBe(true);
      expect(tools.get(name)!.annotations?.readOnlyHint).toBeUndefined();
      expect(tools.get(name)!.description).toContain("xác nhận");
    }
    expect(tools.get("open_request")!.annotations?.untrustedContentHint).toBe(true);
    for (const [, options] of registerTool.mock.calls) expect(options.signal).toBeInstanceOf(AbortSignal);
  });

  it("every inputSchema is a closed object and its enums match the contract", async () => {
    const { tools } = await mountWithTools();
    for (const t of tools.values()) {
      expect(t.inputSchema.type).toBe("object");
      expect(t.inputSchema.additionalProperties).toBe(false);
    }
    const props = (name: string) => tools.get(name)!.inputSchema.properties as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
    expect(props("list_requests").label.enum).toEqual(["trusted", "need_more_evidence", "suspected_fake", "not_photo_verified"]);
    expect(props("list_requests").status.enum).toEqual(["capturing", "assessing", "awaiting_extra", "ready", "needs_human", "capture_expired", "reopened"]);
    expect(props("set_decision").decisions.items.properties.decision.enum).toEqual(["refund", "reject", "request_more_evidence"]);
  });

  it("a browser without WebMCP: the console works and nothing is logged", async () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    expect("modelContext" in document).toBe(false);
    renderConsole();
    expect(await screen.findByText("hộp yêu cầu")).toBeInTheDocument();
    expect(error).not.toHaveBeenCalled();
  });

  it("does nothing outside the seller console: leaving /seller/* removes the tools", async () => {
    const { signal, router } = await mountWithTools();
    expect(signal.aborted).toBe(false);
    await router.navigate("/s/k7m4q2xa");
    expect(await screen.findByText("trang người mua")).toBeInTheDocument();
    // React runs the cleanup of SellerLayout after the new page is shown: wait for it.
    await waitFor(() => expect(signal.aborted).toBe(true));
  });

  it.each(["/s/k7m4q2xa", "/capture", "/done"])("the buyer page %s registers no tool", async (path) => {
    const registerTool = installModelContext();
    renderRoutes(
      [
        { path: "/seller", element: <SellerLayout />, children: [{ path: "requests", element: <p>hộp yêu cầu</p> }] },
        { path: "/s/:shopId", element: <p>trang người mua</p> },
        { path: "/capture", element: <p>trang chụp</p> },
        { path: "/done", element: <p>đã gửi</p> },
      ],
      path,
    );
    await screen.findByText(/trang người mua|trang chụp|đã gửi/);
    expect(registerTool).not.toHaveBeenCalled();
  });

  it("signing out aborts the signal", async () => {
    const { signal } = await mountWithTools();
    await userEvent.click(screen.getByRole("button", { name: /Đăng xuất/ }));
    expect(await screen.findByText("trang đăng nhập")).toBeInTheDocument();
    await waitFor(() => expect(signal.aborted).toBe(true));
  });

  it("not signed in: no tool is registered", async () => {
    clearJar();
    const registerTool = installModelContext();
    renderConsole();
    expect(await screen.findByText("trang đăng nhập")).toBeInTheDocument();
    expect(registerTool).not.toHaveBeenCalled();
  });
});

describe("what a tool returns never holds the buyer (docs/17 section 2.1)", () => {
  const PRIVATE = ["hoa.le@example.com", "Lê Thị Hoa", "mock-assets", "http", "lan.gombattrang@example.com", "0912345678"];

  it("list_requests and open_request: no name, email, image URL, phone", async () => {
    const { call, router } = await mountWithTools();
    const listed = await call("list_requests", {});
    expect(listed.total).toBe(1);
    expect(listed.requests[0]).toMatchObject({ request_id: REQUEST_ID, order_code: "DH-TRIAL2", status: "ready" });

    const opened = await call("open_request", { request_id: REQUEST_ID });
    expect(opened).toMatchObject({ request_id: REQUEST_ID, status: "ready" });
    expect(opened.items[0].buyer_text_untrusted).toBe("Bình bị mẻ ở miệng khi mở hộp.");
    expect(opened.items[0].verdict.signals).toHaveLength(6);
    expect(opened.emails).toEqual([]);
    // The seller sees the page the agent reads.
    await waitFor(() => expect(router.state.location.pathname).toBe(`/seller/requests/${REQUEST_ID}`));

    for (const text of [JSON.stringify(listed), JSON.stringify(opened)]) for (const secret of PRIVATE) expect(text).not.toContain(secret);
  });

  it("an email or phone number typed inside the complaint is hidden", async () => {
    getState().requests[REQUEST_ID]!.items[0]!.complaint_text = "Gọi 0912 345 678 hoặc mail hoa.le@example.com giúp mình";
    const { call } = await mountWithTools();
    const text = JSON.stringify(await call("open_request", { request_id: REQUEST_ID }));
    expect(text).toContain("[đã ẩn]");
    expect(text).not.toContain("hoa.le@example.com");
    expect(text).not.toContain("345 678");
  });

  it("an API error comes back as {error, message_vi}, not a throw", async () => {
    const { call } = await mountWithTools();
    const res = await call("open_request", { request_id: "01KB30B4C6D8E0F2G4H6J8K0ZZ" });
    expect(res.error).toMatch(/not_found/); // the real API says request_not_found, the mock not_found
    expect(typeof res.message_vi).toBe("string");
  });

  it("list_orders, list_products, get_shop_link", async () => {
    const { call } = await mountWithTools();
    const orders = await call("list_orders", {});
    expect(orders.orders.map((o: { order_code: string }) => o.order_code)).toContain("DH-7K2Q9M");
    expect(orders.orders[0]).toHaveProperty("is_trial");
    expect((await call("list_products", {})).products[0]).toEqual({ product_id: expect.any(String), name: expect.any(String), price_vnd: expect.any(Number), in_use: expect.any(Boolean) });
    expect((await call("get_shop_link", {})).shop_url).toMatch(/^http/);
  });

  it("a wrong parameter is a validation error", async () => {
    const { call } = await mountWithTools();
    expect(await call("list_requests", { status: "nonsense" })).toMatchObject({ error: "validation_failed" });
  });
});

describe("set_decision always asks the seller", () => {
  const input = { request_id: REQUEST_ID, decisions: [{ item_id: "i1", decision: "refund", note: "Bình vỡ" }] };

  it("Hủy: no POST, cancelled: true", async () => {
    const { start } = await mountWithTools();
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const pending = start("set_decision", input);
    const d = await dialog();
    expect(within(d).getByText("Agent đề nghị gửi quyết định · đơn DH-TRIAL2")).toBeInTheDocument();
    expect(within(d).getByText(/Bình gốm men lam/)).toBeInTheDocument();
    expect(within(d).getByText(/Hoàn tiền/)).toBeInTheDocument();
    expect(within(d).getByText(/Hệ thống sẽ gửi email kết quả tới người mua/)).toBeInTheDocument();
    expect(within(d).getByRole("button", { name: "Hủy" })).toHaveFocus();
    await userEvent.click(within(d).getByRole("button", { name: "Hủy" }));
    expect(await pending).toMatchObject({ cancelled: true });
    expect(posts(fetchSpy, "/decision")).toHaveLength(0);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it.each([
    ["Esc", async () => userEvent.keyboard("{Escape}")],
    ["a click outside", async () => userEvent.click(screen.getByRole("dialog").parentElement!)],
  ])("%s counts as Hủy", async (_name, close) => {
    const { start } = await mountWithTools();
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const pending = start("set_decision", input);
    await dialog();
    await close();
    expect(await pending).toMatchObject({ cancelled: true });
    expect(posts(fetchSpy, "/decision")).toHaveLength(0);
  });

  it("Đồng ý gửi: exactly one POST with the body shown, and the email status comes back", async () => {
    const { start } = await mountWithTools();
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const pending = start("set_decision", input);
    await userEvent.click(within(await dialog()).getByRole("button", { name: "Đồng ý gửi" }));
    const res = await pending;
    const sent = posts(fetchSpy, "/decision");
    expect(sent).toHaveLength(1);
    expect(JSON.parse((sent[0]![1] as RequestInit).body as string)).toEqual({ items: [{ item_id: "i1", decision: "refund", note: "Bình vỡ" }] });
    expect(res.items[0]).toMatchObject({ item_id: "i1", decision: "refund" });
    expect(res.reopened_item_ids).toEqual([]);
    expect(res.email.status).toBe("sent");
    expect(res.status).toBe("ready");
  });

  it("a line decided request_more_evidence says it will be opened again, and is reported as reopened", async () => {
    const { start } = await mountWithTools();
    const pending = start("set_decision", { request_id: REQUEST_ID, decisions: [{ item_id: "i1", decision: "request_more_evidence" }] });
    const d = await dialog();
    expect(within(d).getByText(/mở lại để người mua gửi yêu cầu mới/)).toBeInTheDocument();
    await userEvent.click(within(d).getByRole("button", { name: "Đồng ý gửi" }));
    expect((await pending).reopened_item_ids).toEqual(["i1"]);
  });

  it("a suspected_fake line the agent wants refunded is flagged 'Nghi giả'", async () => {
    getState().requests[REQUEST_ID]!.items[0]!.label = "suspected_fake";
    const { start } = await mountWithTools();
    const pending = start("set_decision", input);
    const d = await dialog();
    expect(within(d).getByText("Nghi giả")).toBeInTheDocument();
    await userEvent.click(within(d).getByRole("button", { name: "Hủy" }));
    await pending;
  });

  it("an unknown or repeated item_id: an error, no dialog, no POST", async () => {
    const { call } = await mountWithTools();
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const unknown = await call("set_decision", { request_id: REQUEST_ID, decisions: [{ item_id: "i9", decision: "reject" }] });
    expect(unknown).toMatchObject({ error: "validation_failed" });
    const twice = await call("set_decision", {
      request_id: REQUEST_ID,
      decisions: [
        { item_id: "i1", decision: "reject" },
        { item_id: "i1", decision: "refund" },
      ],
    });
    expect(twice).toMatchObject({ error: "validation_failed" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(posts(fetchSpy, "/decision")).toHaveLength(0);
  });

  it("a line that already has a decision: already_decided with the Vietnamese sentence, no dialog, no POST (F5)", async () => {
    getState().requests[REQUEST_ID]!.items[0]!.decision = { decision: "reject", note: null, decided_at: "2026-12-03T01:00:00.000Z" };
    const { call } = await mountWithTools();
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const res = await call("set_decision", input);
    expect(res).toMatchObject({ error: "already_decided", message_vi: "Sản phẩm này đã có quyết định. Muốn đổi, hãy mở lại yêu cầu.", item_ids: ["i1"] });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(posts(fetchSpy, "/decision")).toHaveLength(0);
    expect(getState().requests[REQUEST_ID]!.items[0]!.decision!.decision).toBe("reject");
  });

  it("the API answers 409 already_decided after the seller agreed: the tool returns that error, and the page reads the request again (F5)", async () => {
    server.use(
      http.post("*/api/seller/requests/:id/decision", () => {
        getState().requests[REQUEST_ID]!.items[0]!.decision = { decision: "reject", note: null, decided_at: "2026-12-03T01:00:00.000Z" };
        return HttpResponse.json({ error: { code: "already_decided", message_vi: "Sản phẩm này đã có quyết định. Muốn đổi, hãy mở lại yêu cầu.", details: {} } }, { status: 409 });
      }),
    );
    const { start } = await mountWithTools();
    const pending = start("set_decision", input);
    await userEvent.click(within(await dialog()).getByRole("button", { name: "Đồng ý gửi" }));
    expect(await pending).toEqual({ error: "already_decided", message_vi: "Sản phẩm này đã có quyết định. Muốn đổi, hãy mở lại yêu cầu." });
  });

  it("the description says a line is decided once", async () => {
    const { tools } = await mountWithTools();
    expect(tools.get("set_decision")!.description).toMatch(/chỉ quyết định một lần/);
    expect(tools.get("set_decision")!.description).toMatch(/already_decided/);
  });

  it("a request that cannot be decided now (still capturing): an error, no dialog", async () => {
    getState().requests[REQUEST_ID]!.status = "capturing";
    const { call } = await mountWithTools();
    const res = await call("set_decision", input);
    expect(res.error).toBe("invalid_state");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("has no parameter that skips the dialog: a `confirm: true` passed anyway changes nothing", async () => {
    const { tools, start } = await mountWithTools();
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    expect(JSON.stringify(tools.get("set_decision")!.inputSchema)).not.toMatch(/confirm|skip|force/i);
    const pending = start("set_decision", { ...input, confirm: true });
    const d = await dialog(); // still asked
    expect(posts(fetchSpy, "/decision")).toHaveLength(0);
    await userEvent.click(within(d).getByRole("button", { name: "Hủy" }));
    expect(await pending).toMatchObject({ cancelled: true });
  });

  it("a second change while the dialog is open gets an error, and the first dialog stays", async () => {
    const { start, call } = await mountWithTools();
    const first = start("set_decision", input);
    const d = await dialog();
    const second = await call("create_trial_order", {});
    expect(second).toMatchObject({ error: "confirmation_pending", message_vi: "Đang chờ người bán xác nhận việc trước." });
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
    await userEvent.click(within(d).getByRole("button", { name: "Hủy" }));
    await first;
  });

  it("the signal of the call aborted while the dialog is open counts as Hủy: no POST, the dialog closes", async () => {
    const { start } = await mountWithTools();
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const ac = new AbortController();
    const pending = start("set_decision", input, ac.signal);
    await dialog();
    ac.abort();
    expect(await pending).toMatchObject({ cancelled: true });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(posts(fetchSpy, "/decision")).toHaveLength(0);
  });

  it("while a dialog is open, open_request and set_decision answer 'busy' without moving the page or loading anything", async () => {
    const { start, call, router } = await mountWithTools();
    const first = start("create_trial_order", {});
    const d = await dialog();
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    expect(await call("open_request", { request_id: REQUEST_ID })).toMatchObject({ error: "confirmation_pending" });
    expect(await call("set_decision", input)).toMatchObject({ error: "confirmation_pending" });
    expect(await call("create_order", { items: [{ product_id: VASE }] })).toMatchObject({ error: "confirmation_pending" });
    expect(router.state.location.pathname).toBe("/seller/requests");
    expect(fetchSpy).not.toHaveBeenCalled();
    await userEvent.click(within(d).getByRole("button", { name: "Hủy" }));
    await first;
  });

  it("the dialog names the order, so the seller knows which request it is about", async () => {
    const { start } = await mountWithTools();
    const pending = start("set_decision", input);
    const d = await dialog();
    expect(within(d).getByRole("heading")).toHaveTextContent("đơn DH-TRIAL2");
    await userEvent.click(within(d).getByRole("button", { name: "Hủy" }));
    await pending;
  });

  it("tools removed while a tool is still loading: no dialog appears later, nothing is sent", async () => {
    const qc = new QueryClient();
    const registration = new AbortController();
    let release: () => void = () => {};
    const gate = new Promise<void>((resolve) => (release = resolve));
    const tools = createTools({ navigate: () => gate, queryClient: qc, confirm: requestConfirm, signal: registration.signal, isConfirmPending });
    const setDecision = tools.find((t) => t.name === "set_decision")!;
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const pending = setDecision.execute(input);
    registration.abort(); // the seller signed out or left /seller/*
    release();
    expect(JSON.parse(await pending)).toMatchObject({ cancelled: true });
    expect(isConfirmPending()).toBe(false);
    expect(posts(fetchSpy, "/decision")).toHaveLength(0);
  });

  it("the tools going away (sign-out) while the dialog is open counts as Hủy", async () => {
    const { start } = await mountWithTools();
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const pending = start("set_decision", input);
    await dialog();
    await userEvent.click(screen.getByRole("button", { name: /Đăng xuất/ }));
    expect(await pending).toMatchObject({ cancelled: true });
    expect(posts(fetchSpy, "/decision")).toHaveLength(0);
  });
});

describe("the dialog", () => {
  const input = { request_id: REQUEST_ID, decisions: [{ item_id: "i1", decision: "reject" }] };

  it("keeps focus inside: focus that lands outside goes back to Hủy, and the old focus returns on close", async () => {
    const { start } = await mountWithTools();
    const outside = document.createElement("button");
    document.body.append(outside);
    outside.focus();
    const pending = start("set_decision", input);
    const d = await dialog();
    expect(within(d).getByRole("button", { name: "Hủy" })).toHaveFocus();
    outside.focus();
    await waitFor(() => expect(within(d).getByRole("button", { name: "Hủy" })).toHaveFocus());
    await userEvent.click(within(d).getByRole("button", { name: "Hủy" }));
    await pending;
    await waitFor(() => expect(outside).toHaveFocus());
    outside.remove();
  });

  it("one Esc closes the dialog only: a listener of the page under it (the assistant drawer) does not see it", async () => {
    const { start } = await mountWithTools();
    const pageListener = vi.fn();
    document.addEventListener("keydown", pageListener);
    const pending = start("set_decision", input);
    await dialog();
    await userEvent.keyboard("{Escape}");
    expect(await pending).toMatchObject({ cancelled: true });
    expect(pageListener).not.toHaveBeenCalled();
    await userEvent.keyboard("{Escape}"); // no dialog now: the page gets Esc as before
    expect(pageListener).toHaveBeenCalledTimes(1);
    document.removeEventListener("keydown", pageListener);
  });
});

describe("create_order and create_trial_order ask the seller too", () => {
  it("without order_code: takes the suggested code and shows it in the dialog; Hủy sends nothing", async () => {
    const { start } = await mountWithTools();
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const pending = start("create_order", { items: [{ product_id: VASE, quantity: 2 }] });
    const d = await dialog();
    expect(fetchSpy.mock.calls.some(([url]) => String(url).includes("/order-code-suggestion"))).toBe(true);
    expect(within(d).getByText(/Agent đề nghị tạo đơn [A-Z0-9-]+/)).toBeInTheDocument();
    expect(within(d).getByText("Bình gốm men lam")).toBeInTheDocument();
    expect(within(d).getByText("Số lượng: 2")).toBeInTheDocument();
    await userEvent.click(within(d).getByRole("button", { name: "Hủy" }));
    expect(await pending).toMatchObject({ cancelled: true });
    expect(posts(fetchSpy, "/api/seller/orders")).toHaveLength(0);
  });

  it("Đồng ý gửi creates the order and returns its code, lines and total", async () => {
    const { start } = await mountWithTools();
    const pending = start("create_order", { order_code: "DH-AGENT1", items: [{ product_id: VASE, quantity: 2 }] });
    await userEvent.click(within(await dialog()).getByRole("button", { name: "Đồng ý gửi" }));
    expect(await pending).toEqual({ order_code: "DH-AGENT1", items: [{ product_name: "Bình gốm men lam", quantity: 2, line_value_vnd: 1_700_000 }], order_value_vnd: 1_700_000 });
  });

  it("an unknown product or a repeated one is an error without a dialog", async () => {
    const { call } = await mountWithTools();
    expect(await call("create_order", { items: [{ product_id: "01KB2XZZZZZZZZZZZZZZZZZZZZ" }] })).toMatchObject({ error: "validation_failed" });
    expect(await call("create_order", { items: [{ product_id: VASE }, { product_id: VASE }] })).toMatchObject({ error: "validation_failed" });
    expect(await call("create_order", { items: [] })).toMatchObject({ error: "validation_failed" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("create_trial_order: Hủy sends nothing; Đồng ý gửi returns the new order", async () => {
    const { start } = await mountWithTools();
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const first = start("create_trial_order", {});
    await userEvent.click(within(await dialog()).getByRole("button", { name: "Hủy" }));
    expect(await first).toMatchObject({ cancelled: true });
    expect(posts(fetchSpy, "/orders/trial")).toHaveLength(0);

    const second = start("create_trial_order", {});
    await userEvent.click(within(await dialog()).getByRole("button", { name: "Đồng ý gửi" }));
    const res = await second;
    expect(res.order_code).toMatch(/^DH-/);
    expect(posts(fetchSpy, "/orders/trial")).toHaveLength(1);
  });
});
