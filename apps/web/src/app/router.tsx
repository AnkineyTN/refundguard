import { lazy, Suspense, type ComponentType } from "react";
import { createBrowserRouter } from "react-router";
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
        { path: "/s/:shopSlug", element: page(() => import("@/features/buyer/RequestFormPage")) },
        { path: "/r/:requestCode", element: page(() => import("@/features/buyer/TrackingPage")) },
        { path: "/r/:requestCode/capture", element: page(() => import("@/features/buyer/CapturePage")) },
        { path: "/demo", element: page(() => import("@/features/common/DemoPage")) },
        { path: "/seller/login", element: page(() => import("@/features/seller/LoginPage")) },
        {
          path: "/seller",
          element: page(() => import("@/features/seller/SellerLayout")),
          children: [
            { index: true, element: page(() => import("@/features/seller/DashboardPage")) },
            { path: "requests", element: page(() => import("@/features/seller/QueuePage")) },
            { path: "requests/:id", element: page(() => import("@/features/seller/VerdictPage")) },
            { path: "products", element: page(() => import("@/features/seller/ProductsPage")) },
          ],
        },
        { path: "*", element: <p className="p-6 text-center">Không tìm thấy trang.</p> },
      ],
    },
  ]);
}
