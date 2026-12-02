import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderRoutes } from "@/test/render";
import DemoPage from "./DemoPage";
import HomePage from "./HomePage";

/** Data that exists only in the mock store: shop, demo account, order codes. */
const MOCK_ONLY = /k7m4q2xa|0912345678|demo1234|DH-7K2Q9M|DH-3P8XWA|DH-CUP2X2|DH-TRIAL2/;

const page = (el: React.ReactElement) => renderRoutes([{ path: "/", element: el }], "/");
const hrefs = () => screen.getAllByRole("link").map((a) => a.getAttribute("href"));

afterEach(() => vi.unstubAllEnvs());

describe("/demo and the home page on the real build (no MSW)", () => {
  it("/demo has no mock shop, account or order code; it sends to login or sign-up and says where the shop link is", () => {
    vi.stubEnv("VITE_API_REAL", "buyer,seller");
    const { container } = page(<DemoPage />);
    expect(container.innerHTML).not.toMatch(MOCK_ONLY);
    expect(screen.queryByLabelText(/Mã QR/)).not.toBeInTheDocument();
    expect(screen.getByTestId("demo-steps")).toHaveTextContent(
      "Đăng nhập bằng tài khoản dùng thử trong hướng dẫn kèm bài nộp, hoặc đăng ký tài khoản mới",
    );
    expect(hrefs()).toEqual(expect.arrayContaining(["/seller/login", "/seller/register"]));
    expect(screen.getByText("Sau khi đăng nhập, link shop và mã QR nằm ở tab Link shop.")).toBeInTheDocument();
    expect(screen.queryByText(/Kịch bản/)).not.toBeInTheDocument();
  });

  it("the home page hides the button to the mock shop", () => {
    vi.stubEnv("VITE_API_REAL", "buyer,seller");
    const { container } = page(<HomePage />);
    expect(container.innerHTML).not.toMatch(MOCK_ONLY);
    expect(screen.queryByRole("link", { name: /Tôi là người mua/ })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Tôi là người bán/ })).toHaveAttribute("href", "/seller/login");
    expect(screen.getByRole("link", { name: /Dùng thử bản demo/ })).toHaveAttribute("href", "/demo");
  });
});

describe("/demo and the home page on the mock build", () => {
  it("keep the mock shop link, the demo account, the order codes and the scenarios", () => {
    vi.stubEnv("VITE_API_REAL", "");
    page(<DemoPage />);
    expect(screen.getByText(/0912345678/)).toBeInTheDocument();
    expect(screen.getByText("DH-7K2Q9M")).toBeInTheDocument();
    expect(screen.getByText("Kịch bản (bản mock)")).toBeInTheDocument();
    expect(hrefs().some((h) => h?.startsWith("/s/k7m4q2xa"))).toBe(true);
  });

  it("the home page keeps the buyer button to the mock shop", () => {
    vi.stubEnv("VITE_API_REAL", "");
    page(<HomePage />);
    expect(screen.getByRole("link", { name: /Tôi là người mua/ })).toHaveAttribute("href", "/s/k7m4q2xa");
  });
});
