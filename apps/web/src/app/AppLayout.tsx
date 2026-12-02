import { ShieldCheck } from "lucide-react";
import { lazy, Suspense } from "react";
import { Link, Outlet, useLocation } from "react-router";
import { ThemeToggle } from "@/lib/theme";

const DevPanel = lazy(() => import("@/mocks/devpanel/DevPanel"));

export function AppLayout({ mocking }: { mocking: boolean }) {
  // The request pages hold the assistant chat as a column on wide screens, so they get a wider page there.
  const wideRequests = /^\/seller\/requests(\/|$)/.test(useLocation().pathname);
  return (
    <div className="relative flex min-h-dvh flex-col overflow-x-clip bg-gradient-to-br from-slate-50 via-indigo-50/40 to-violet-50/30 text-slate-900 transition-colors duration-200 dark:from-slate-950 dark:via-indigo-950/20 dark:to-slate-950 dark:text-slate-100">
      <div aria-hidden className="pointer-events-none fixed inset-0 overflow-hidden">
        <div className="absolute -top-28 -left-24 size-96 rounded-full bg-indigo-400/15 blur-3xl dark:bg-indigo-600/10" />
        <div className="absolute top-1/3 -right-24 size-80 rounded-full bg-violet-400/15 blur-3xl dark:bg-violet-600/10" />
      </div>

      <header className="sticky top-0 z-30 border-b border-slate-200/70 bg-white/80 backdrop-blur-md transition-colors duration-200 dark:border-slate-800/80 dark:bg-slate-900/80">
        <div className="mx-auto flex h-[calc(var(--header-h)-1px)] max-w-5xl items-center justify-between gap-3 px-4">
          <Link to="/" className="group flex items-center gap-2.5 font-semibold tracking-tight text-slate-900 dark:text-white">
            <span className="flex size-8 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-violet-600 text-white shadow-sm shadow-indigo-500/30 transition-transform duration-200 group-hover:scale-105">
              <ShieldCheck className="size-4.5" aria-hidden />
            </span>
            <span className="text-base font-bold">Thật Không?</span>
          </Link>
          <div className="flex items-center gap-2.5">
            <span className="hidden rounded-full border border-indigo-200/70 bg-indigo-50/80 px-3 py-1 text-xs font-medium text-indigo-700 sm:inline-flex dark:border-indigo-800/60 dark:bg-indigo-950/50 dark:text-indigo-300">
              AI chỉ gợi ý, người bán quyết định
            </span>
            <ThemeToggle />
          </div>
        </div>
      </header>

      <main className={`relative z-10 mx-auto w-full max-w-5xl flex-1 px-3 py-5 sm:px-4 sm:py-7 ${wideRequests ? "xl:max-w-[1440px]" : ""} ${mocking ? "pb-16" : ""}`}>
        <Outlet />
      </main>

      {mocking && (
        <>
          <div className="pointer-events-none fixed inset-x-0 bottom-0 z-40 bg-amber-400/95 px-3 py-1 text-center text-xs font-medium text-amber-950 backdrop-blur-xs dark:bg-amber-500/90">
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
