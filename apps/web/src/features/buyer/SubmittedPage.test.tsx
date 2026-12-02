import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { describe, expect, it } from "vitest";
import SubmittedPage from "./SubmittedPage";

function renderDone(state?: unknown) {
  const router = createMemoryRouter([{ path: "/done", element: <SubmittedPage /> }], { initialEntries: [{ pathname: "/done", state }] });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

describe("SubmittedPage", () => {
  it("lists the products sent as 'Tên x số lượng'", () => {
    renderDone({
      claimed: [
        { product_name: "Bộ 6 chén men rạn", quantity: 3 },
        { product_name: "Áo thun cotton xanh", quantity: 1 },
      ],
    });
    expect(screen.getByTestId("claimed-items")).toHaveTextContent("2 sản phẩm (Bộ 6 chén men rạn x3, Áo thun cotton xanh x1)");
  });

  it("after the capture screen it lists what was sent without saying photos were not needed", () => {
    renderDone({ claimed: [{ product_name: "Cốc gốm men lam", quantity: 3 }], captured: true });
    expect(screen.getByTestId("claimed-items")).toHaveTextContent("Sản phẩm đã gửi: Cốc gốm men lam x3.");
    expect(screen.getByTestId("claimed-items")).not.toHaveTextContent("không cần chụp");
  });

  it("without router state it only thanks the buyer", () => {
    renderDone();
    expect(screen.getByText("Đã gửi, người bán sẽ phản hồi")).toBeInTheDocument();
    expect(screen.queryByTestId("claimed-items")).not.toBeInTheDocument();
  });
});
