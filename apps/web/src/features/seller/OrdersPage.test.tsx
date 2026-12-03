import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { sellerHandlers } from "@/mocks/handlers/seller";
import { clearJar, setSellerCookie } from "@/mocks/jar";
import { getState, resetStore, transact, updateSettings } from "@/mocks/store";
import { register } from "@/mocks/store/seller";
import { renderRoutes } from "@/test/render";
import OrdersPage, { ORDER_LOCKED_VI } from "./OrdersPage";

const server = setupServer(...sellerHandlers);
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
beforeEach(() => {
  resetStore();
  clearJar();
  updateSettings({ latency: "fast", scenario: "all_pass" });
  setSellerCookie({ shop_id: "k7m4q2xa" });
  vi.spyOn(window, "confirm").mockReturnValue(true);
});
afterEach(() => {
  server.resetHandlers();
  vi.restoreAllMocks();
});
afterAll(() => server.close());

const open = () => renderRoutes([{ path: "/seller/orders", element: <OrdersPage /> }], "/seller/orders");
const card = async (code: string) => within(await screen.findByTestId(`order-card-${code}`));

describe("OrdersPage", () => {
  it("each line shows the name, its quantity tag and its value, the card ends with the order total, and no refund note shows", async () => {
    open();
    const cup = await card("DH-CUP2X2");
    const rows = cup.getAllByTestId("order-line-row");
    expect(rows[0]).toHaveTextContent("Cốc gốm men lamSL: 2 · 240.000 ₫");
    expect(within(rows[0]!).getByTestId("quantity-tag")).toHaveTextContent("SL: 2");
    expect(rows[1]).toHaveTextContent("Tai nghe không dâySL: 1 · 650.000 ₫");
    // The total closes the card body: it follows the last line row, in the element right after the list of lines.
    const total = cup.getByTestId("order-value");
    expect(total).toHaveTextContent("890.000 ₫");
    expect(rows[1]!.compareDocumentPosition(total) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(rows[1]!.closest("ul")!.nextElementSibling).toContainElement(total);
    expect(cup.getAllByTestId("order-value")).toHaveLength(1);
    // DH-TRIAL2 has an open request on its first line; the order list says nothing about it.
    const trial = await card("DH-TRIAL2");
    expect(trial.queryByText("Chưa có yêu cầu")).not.toBeInTheDocument();
    expect(trial.queryByText(/Đáng tin|Nghi giả|Đã có kết luận|Cần thêm bằng chứng/)).not.toBeInTheDocument();
  });

  it("Sửa and Xóa are locked, with the note, on an order that has had a request; open on one that has not", async () => {
    open();
    const trial = await card("DH-TRIAL2");
    expect(trial.getByRole("button", { name: "Sửa" })).toBeDisabled();
    expect(trial.getByRole("button", { name: "Xóa" })).toBeDisabled();
    expect(trial.getByText(ORDER_LOCKED_VI)).toBeInTheDocument();
    expect(ORDER_LOCKED_VI).toBe("Đơn đã có yêu cầu hoàn hàng nên không sửa hay xóa được.");
    const free = await card("DH-3P8XWA");
    expect(free.getByRole("button", { name: "Sửa" })).toBeEnabled();
    expect(free.getByRole("button", { name: "Xóa" })).toBeEnabled();
    expect(free.queryByText(ORDER_LOCKED_VI)).not.toBeInTheDocument();
  });

  it("Sửa opens the form with the order's lines and a fixed code; Lưu thay đổi sends PUT and the list shows the new quantity", async () => {
    open();
    const free = await card("DH-3P8XWA");
    await userEvent.click(free.getByRole("button", { name: "Sửa" }));
    const form = within(screen.getAllByTestId("order-edit-form")[0]!);
    expect(form.getByLabelText("Mã đơn")).toHaveValue("DH-3P8XWA");
    expect(form.getByLabelText("Mã đơn")).toHaveAttribute("readonly");
    expect(form.getByLabelText("Số lượng dòng 1")).toHaveValue("1");
    expect(form.getAllByTestId("order-line")[0]).toHaveTextContent("Số lượng");
    await userEvent.click(form.getByRole("button", { name: "Tăng số lượng dòng 1" }));
    await userEvent.click(form.getByRole("button", { name: "Tăng số lượng dòng 1" }));
    await userEvent.click(form.getByRole("button", { name: "Lưu thay đổi" }));
    await waitFor(() => expect(screen.queryByTestId("order-edit-form")).not.toBeInTheDocument());
    await waitFor(async () => expect((await card("DH-3P8XWA")).getByTestId("order-line-row")).toHaveTextContent("Áo thun cotton xanhSL: 3 · 567.000 ₫"));
    const saved = getState().orders.find((o) => o.order_code === "DH-3P8XWA")!;
    expect(saved.items.map((i) => [i.quantity, i.line_value_vnd])).toEqual([[3, 567_000]]);
    expect(saved.order_value_vnd).toBe(567_000);
  });

  it("Tạo đơn dùng thử on a new shop without sample products shows the server's sentence, not the generic error", async () => {
    const shop = transact((s, c) =>
      register(s, c, { full_name: "Trần Bình", phone: "0933222111", email: "binh@example.com", shop_name: "Đồ gỗ Bình", password: "matkhau123" }),
    );
    clearJar();
    setSellerCookie({ shop_id: shop.shop_id });
    open();
    await userEvent.click(await screen.findByRole("button", { name: /Tạo đơn dùng thử/ }));
    expect(await screen.findByText("Shop chưa có sản phẩm mẫu để tạo đơn dùng thử.")).toBeInTheDocument();
    expect(screen.queryByText(/Có lỗi khi kết nối/)).not.toBeInTheDocument();
  });

  it("Xóa asks first; a no keeps the order, a yes deletes it", async () => {
    open();
    const free = await card("DH-3P8XWA");
    vi.mocked(window.confirm).mockReturnValueOnce(false);
    await userEvent.click(free.getByRole("button", { name: "Xóa" }));
    expect(window.confirm).toHaveBeenCalledWith("Xóa đơn này? Không hoàn tác được.");
    expect(getState().orders.some((o) => o.order_code === "DH-3P8XWA")).toBe(true);
    await userEvent.click(free.getByRole("button", { name: "Xóa" }));
    await waitFor(() => expect(screen.queryByTestId("order-card-DH-3P8XWA")).not.toBeInTheDocument());
    expect(getState().orders.some((o) => o.order_code === "DH-3P8XWA")).toBe(false);
  });

  it("409 order_has_requests on Xóa (a request arrived after the list loaded): shows the sentence and locks the card", async () => {
    open();
    const free = await card("DH-3P8XWA");
    transact((s) => {
      s.orders.find((o) => o.order_code === "DH-3P8XWA")!.has_requests = true;
    });
    await userEvent.click(free.getByRole("button", { name: "Xóa" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(ORDER_LOCKED_VI);
    await waitFor(async () => expect((await card("DH-3P8XWA")).getByRole("button", { name: "Sửa" })).toBeDisabled());
    expect(getState().orders.some((o) => o.order_code === "DH-3P8XWA")).toBe(true);
  });

  it("409 order_has_requests on Lưu thay đổi: the form closes, the sentence shows", async () => {
    open();
    const free = await card("DH-3P8XWA");
    await userEvent.click(free.getByRole("button", { name: "Sửa" }));
    transact((s) => {
      s.orders.find((o) => o.order_code === "DH-3P8XWA")!.has_requests = true;
    });
    const form = within(screen.getByTestId("order-edit-form"));
    await userEvent.click(form.getByRole("button", { name: "Tăng số lượng dòng 1" }));
    await userEvent.click(form.getByRole("button", { name: "Lưu thay đổi" }));
    await waitFor(() => expect(screen.queryByTestId("order-edit-form")).not.toBeInTheDocument());
    expect(within(screen.getByTestId("order-card-DH-3P8XWA")).getByRole("alert")).toHaveTextContent(ORDER_LOCKED_VI);
    expect(getState().orders.find((o) => o.order_code === "DH-3P8XWA")!.items[0]!.quantity).toBe(1);
  });
});

describe("OrdersPage quick search (G1)", () => {
  const box = () => screen.getByRole("searchbox", { name: "Tìm theo mã đơn" });
  const codes = () => screen.getAllByTestId(/^order-card-/).map((el) => el.dataset["testid"]!.replace("order-card-", ""));

  it("filters the list by a part of the order code, and clearing shows all of it again", async () => {
    open();
    await card("DH-CUP2X2");
    const all = codes();
    expect(all).toHaveLength(4);
    expect(box()).toHaveAttribute("placeholder", "Tìm theo mã đơn");
    await userEvent.type(box(), "dh cup");
    expect(codes()).toEqual(["DH-CUP2X2"]);
    await userEvent.clear(box());
    expect(codes()).toEqual(all);
  });

  it("no match says Không tìm thấy", async () => {
    open();
    await card("DH-CUP2X2");
    await userEvent.type(box(), "zzzz");
    expect(screen.getByText("Không tìm thấy")).toBeInTheDocument();
    expect(screen.queryByTestId(/^order-card-/)).not.toBeInTheDocument();
    await userEvent.clear(box());
    expect(screen.queryByText("Không tìm thấy")).not.toBeInTheDocument();
  });
});
