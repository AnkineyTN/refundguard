import { Inbox, LogOut, Package, QrCode, ShoppingBag, Store } from "lucide-react";
import { NavLink, Navigate, Outlet, useLocation, useNavigate } from "react-router";
import { isApiError } from "@/api/errors";
import { Button } from "@/components/ui/button";
import { AssistantProvider } from "@/features/assistant/AssistantProvider";
import { cn } from "@/lib/utils";
import { useLogout, useSellerMe } from "@/queries/seller";
import { ConfirmHost } from "@/webmcp/confirm";
import { useWebMcp } from "@/webmcp/useWebMcp";

const tab = ({ isActive }: { isActive: boolean }) =>
  cn(
    "inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xl px-3 py-1.5 text-sm font-medium transition-all duration-200",
    isActive
      ? "bg-gradient-to-r from-indigo-600 to-violet-600 text-white shadow-sm shadow-indigo-500/25 dark:from-indigo-500 dark:to-violet-500"
      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-white",
  );

/** Guard for /seller/*: no session → /seller/login. */
export default function SellerLayout() {
  const me = useSellerMe();
  const logout = useLogout();
  const navigate = useNavigate();
  const location = useLocation();
  useWebMcp(me.isSuccess); // P2: tools for the browser's agent, only while the seller is signed in
  if (me.isPending) return <p className="p-6 text-center text-sm text-slate-500 dark:text-slate-400">Đang tải…</p>;
  if (me.isError) {
    if (isApiError(me.error, "unauthenticated")) return <Navigate to="/seller/login" replace state={{ from: location.pathname }} />;
    return <p className="p-6 text-center text-sm text-rose-600 dark:text-rose-400">Không tải được tài khoản.</p>;
  }
  return (
    <div className="animate-fade-in flex flex-col gap-4 sm:gap-5">
      <nav className="flex flex-col gap-2 rounded-2xl border border-slate-200/80 bg-white/85 p-2.5 shadow-xs backdrop-blur-sm md:flex-row md:items-center md:gap-1.5 md:p-2 dark:border-slate-800 dark:bg-slate-900/85">
        <div className="flex items-center justify-between gap-2 md:contents">
          <span className="inline-flex min-w-0 items-center gap-2 rounded-xl bg-indigo-50 px-3 py-1.5 text-sm font-semibold text-indigo-700 md:mr-1 dark:bg-indigo-950/60 dark:text-indigo-300">
            <Store className="size-4 shrink-0" aria-hidden />
            <span className="truncate">{me.data.shop_name}</span>
          </span>
          <Button
            variant="ghost"
            size="sm"
            className="shrink-0 text-slate-600 hover:text-rose-600 md:order-last md:ml-auto dark:text-slate-400 dark:hover:text-rose-400"
            onClick={() => logout.mutate(undefined, { onSettled: () => navigate("/seller/login") })}
          >
            <LogOut className="size-3.5" aria-hidden />
            Đăng xuất
          </Button>
        </div>
        <div className="no-scrollbar flex items-center gap-1.5 overflow-x-auto pb-0.5 md:overflow-visible md:pb-0">
          <NavLink to="/seller/requests" className={tab}>
            <Inbox className="size-4" aria-hidden />
            Yêu cầu hoàn hàng
          </NavLink>
          <NavLink to="/seller/orders" className={tab}>
            <ShoppingBag className="size-4" aria-hidden />
            Đơn hàng
          </NavLink>
          <NavLink to="/seller/products" className={tab}>
            <Package className="size-4" aria-hidden />
            Sản phẩm
          </NavLink>
          <NavLink to="/seller/link" className={tab}>
            <QrCode className="size-4" aria-hidden />
            Link shop
          </NavLink>
        </div>
      </nav>
      <AssistantProvider>
        <Outlet />
      </AssistantProvider>
      <ConfirmHost />
    </div>
  );
}
