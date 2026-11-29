import type { OrderLookupResult } from "@refundguard/contracts/types";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { errorMessageVi } from "@/api/errors";
import { Alert } from "@/components/ui/alert";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useOrderLookup } from "@/queries/buyer";
import { ProductPicker } from "./ProductPicker";

/** After a successful lookup: the products of that order, so the buyer picks the one to claim. */
export default function ProductPickPage() {
  const { shopId = "", orderCode = "" } = useParams();
  const navigate = useNavigate();
  const initial = (useLocation().state as { lookup?: OrderLookupResult } | null)?.lookup;
  const lookup = useOrderLookup(shopId, orderCode, initial);

  if (lookup.isPending) return <p className="p-6 text-center text-sm text-slate-500">Đang tải…</p>;
  if (lookup.isError)
    return (
      <div className="mx-auto flex max-w-md flex-col gap-3">
        <Alert tone="error">{errorMessageVi(lookup.error)}</Alert>
        <Link to={`/s/${shopId}`} className="text-center text-sm underline">
          Nhập lại mã đơn
        </Link>
      </div>
    );
  return (
    <Card className="mx-auto max-w-md">
      <CardHeader>
        <CardTitle>Đơn {lookup.data.order_code}</CardTitle>
        <CardDescription>Đơn có {lookup.data.items.length} món. Chọn đúng món bị lỗi.</CardDescription>
      </CardHeader>
      <CardContent>
        <ProductPicker
          items={lookup.data.items}
          onPick={(productId) => navigate(`/s/${shopId}/o/${encodeURIComponent(lookup.data.order_code)}/p/${productId}`)}
        />
      </CardContent>
    </Card>
  );
}
