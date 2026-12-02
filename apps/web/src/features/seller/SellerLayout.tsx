import { Inbox, LogOut, Package, QrCode, ShoppingBag, Store } from "lucide-react";
import { NavLink, Navigate, Outlet, useLocation, useNavigate } from "react-router";
import { isApiError } from "@/api/errors";
import { Button } from "@/components/ui/button";
import { AssistantProvider } from "@/features/assistant/AssistantProvider";
import { cn } from "@/lib/utils";
import { useLogout, useSellerMe } from "@/queries/seller";

const tab = ({ isActive }: { isActive: boolean }) =>
  cn(
    "inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-sm font-medium transition-all duration-200",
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
  if (me.isPending) return <p className="p-6 text-center text-sm text-slate-500 dark:text-slate-400">Đang tải…</p>;
  if (me.isError) {
    if (isApiError(me.error, "unauthenticated")) return <Navigate to="/seller/login" replace state={{ from: location.pathname }} />;
    return <p className="p-6 text-center text-sm text-rose-600 dark:text-rose-400">Không tải được tài khoản.</p>;
  }
  return (
    <div className="animate-fade-in flex flex-col gap-5">
      <nav className="flex flex-wrap items-center gap-1.5 rounded-2xl border border-slate-200/80 bg-white/85 p-2 shadow-xs backdrop-blur-sm dark:border-slate-800 dark:bg-slate-900/85">
        <span className="mr-1 inline-flex items-center gap-2 rounded-xl bg-indigo-50 px-3 py-1.5 text-sm font-semibold text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
          <Store className="size-4" aria-hidden />
          {me.data.shop_name}
        </span>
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
        <Button
          variant="ghost"
          size="sm"
          className="ml-auto text-slate-600 hover:text-rose-600 dark:text-slate-400 dark:hover:text-rose-400"
          onClick={() => logout.mutate(undefined, { onSettled: () => navigate("/seller/login") })}
        >
          <LogOut className="size-3.5" aria-hidden />
          Đăng xuất
        </Button>
      </nav>
      <AssistantProvider>
        <Outlet />
      </AssistantProvider>
    </div>
  );
}
