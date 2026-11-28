import { lazy, Suspense } from "react";
import { Link, Outlet } from "react-router";

const DevPanel = lazy(() => import("@/mocks/devpanel/DevPanel"));

export function AppLayout({ mocking }: { mocking: boolean }) {
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3">
          <Link to="/" className="font-semibold">
            RefundGuard
          </Link>
          <span className="text-xs text-slate-500">AI chỉ gợi ý, người bán quyết định</span>
        </div>
      </header>
      <main className={`mx-auto w-full max-w-5xl flex-1 px-3 py-4 sm:px-4 sm:py-6 ${mocking ? "pb-16" : ""}`}>
        <Outlet />
      </main>
      {mocking && (
        <>
          <div className="pointer-events-none fixed inset-x-0 bottom-0 z-40 bg-amber-400/95 px-3 py-1 text-center text-xs font-medium text-amber-950">
            Chế độ mock — dữ liệu chỉ lưu trên trình duyệt này
          </div>
          <Suspense fallback={null}>
            <DevPanel />
          </Suspense>
        </>
      )}
    </div>
  );
}
