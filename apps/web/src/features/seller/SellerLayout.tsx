import { NavLink, Navigate, Outlet, useLocation, useNavigate } from "react-router";
import { isApiError } from "@/api/errors";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { useLogout, useSellerMe } from "@/queries/seller";

const tab = ({ isActive }: { isActive: boolean }) => cn("rounded-md px-3 py-1.5 text-sm", isActive ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-100");

/** Guard for /seller/*: no session → /seller/login. */
export default function SellerLayout() {
  const me = useSellerMe();
  const logout = useLogout();
  const navigate = useNavigate();
  const location = useLocation();
  if (me.isPending) return <p className="p-6 text-center text-sm text-slate-500">Đang tải…</p>;
  if (me.isError) {
    if (isApiError(me.error, "unauthenticated")) return <Navigate to="/seller/login" replace state={{ from: location.pathname }} />;
    return <p className="p-6 text-center text-sm text-red-700">Không tải được tài khoản.</p>;
  }
  return (
    <div className="flex flex-col gap-4">
      <nav className="flex flex-wrap items-center gap-1 border-b border-slate-200 pb-2">
        <span className="mr-2 font-medium">{me.data.shop_name}</span>
        <NavLink to="/seller/requests" className={tab}>
          Yêu cầu hoàn hàng
        </NavLink>
        <NavLink to="/seller/orders" className={tab}>
          Đơn hàng
        </NavLink>
        <NavLink to="/seller/products" className={tab}>
          Sản phẩm
        </NavLink>
        <NavLink to="/seller/link" className={tab}>
          Link shop
        </NavLink>
        <Button variant="ghost" size="sm" className="ml-auto" onClick={() => logout.mutate(undefined, { onSettled: () => navigate("/seller/login") })}>
          Đăng xuất
        </Button>
      </nav>
      <Outlet />
    </div>
  );
}
