import { errorMessageVi } from "@/api/errors";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { REQUEST_STATUS_VI } from "@/lib/sellerLabels";
import { useCreateOrder, useCreateTrialOrder, useOrderCodeSuggestion, useOrders, useProducts } from "@/queries/seller";
import { OrderForm } from "./OrderForm";

const vnd = new Intl.NumberFormat("vi-VN", { style: "currency", currency: "VND" });

export default function OrdersPage() {
  const orders = useOrders();
  const products = useProducts();
  const suggestion = useOrderCodeSuggestion();
  const create = useCreateOrder();
  const trial = useCreateTrialOrder();
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={() => trial.mutate()} disabled={trial.isPending}>
          Tạo đơn dùng thử
        </Button>
        {trial.data && (
          <span className="text-sm">
            Mã đơn mới: <strong className="font-mono">{trial.data.order_code}</strong>
          </span>
        )}
        {trial.isError && <Alert tone="error">{errorMessageVi(trial.error)}</Alert>}
      </div>
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Tạo đơn hàng</CardTitle>
        </CardHeader>
        <CardContent>
          {products.data && suggestion.data && (
            <OrderForm
              key={suggestion.data.order_code}
              products={products.data.items}
              suggestedCode={suggestion.data.order_code}
              onSubmit={(b) => create.mutate(b)}
              pending={create.isPending}
              error={create.error}
            />
          )}
        </CardContent>
      </Card>
      {orders.data?.items.map((o) => (
        <Card key={o.order_code}>
          <CardContent className="flex flex-col gap-1 pt-4 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono font-medium">{o.order_code}</span>
              {o.is_trial && <Badge variant="secondary">Đơn dùng thử</Badge>}
              {o.order_value_vnd !== null && <span className="text-slate-500">{vnd.format(o.order_value_vnd)}</span>}
            </div>
            <ul className="pl-1">
              {o.items.map((i) => {
                const active = o.active_requests.find((r) => r.product_id === i.product_id);
                return (
                  <li key={i.product_id} className="flex justify-between gap-2">
                    <span>{i.product_name}</span>
                    <span className="text-slate-500">{active ? REQUEST_STATUS_VI[active.status] : "Chưa có yêu cầu"}</span>
                  </li>
                );
              })}
            </ul>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
