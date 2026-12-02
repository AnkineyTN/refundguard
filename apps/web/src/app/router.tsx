import { lazy, Suspense, type ComponentType } from "react";
import { createBrowserRouter, Navigate } from "react-router";
import { AppLayout } from "./AppLayout";
import { RouteError } from "./RouteError";

function page(load: () => Promise<{ default: ComponentType }>) {
  const C = lazy(load);
  return (
    <Suspense fallback={<p className="p-6 text-center text-sm text-slate-500">Đang tải…</p>}>
      <C />
    </Suspense>
  );
}

export function createRouter(mocking: boolean) {
  return createBrowserRouter([
    {
      element: <AppLayout mocking={mocking} />,
      errorElement: <RouteError />,
      children: [
        { path: "/", element: page(() => import("@/features/common/HomePage")) },
        { path: "/demo", element: page(() => import("@/features/common/DemoPage")) },
        { path: "/s/:shopId", element: page(() => import("@/features/buyer/ShopPage")) },
        { path: "/capture", element: page(() => import("@/features/buyer/CapturePage")) },
        { path: "/h", element: page(() => import("@/features/buyer/HandoffRedeemPage")) },
        { path: "/done", element: page(() => import("@/features/buyer/SubmittedPage")) },
        { path: "/seller/login", element: page(() => import("@/features/seller/LoginPage")) },
        { path: "/seller/register", element: page(() => import("@/features/seller/RegisterPage")) },
        {
          path: "/seller",
          element: page(() => import("@/features/seller/SellerLayout")),
          children: [
            { index: true, element: <Navigate to="/seller/requests" replace /> },
            {
              // The assistant chat shows on these two pages only; its conversation lives in SellerLayout.
              element: page(() => import("@/features/assistant/AssistantShell")),
              children: [
                { path: "requests", element: page(() => import("@/features/seller/InboxPage")) },
                { path: "requests/:id", element: page(() => import("@/features/seller/VerdictPage")) },
              ],
            },
            { path: "orders", element: page(() => import("@/features/seller/OrdersPage")) },
            { path: "orders/:orderCode", element: page(() => import("@/features/seller/OrderDetailPage")) },
            { path: "products", element: page(() => import("@/features/seller/ProductsPage")) },
            { path: "link", element: page(() => import("@/features/seller/ShopLinkPage")) },
          ],
        },
        { path: "*", element: <p className="p-6 text-center">Không tìm thấy trang.</p> },
      ],
    },
  ]);
}
