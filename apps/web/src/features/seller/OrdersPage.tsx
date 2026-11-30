import { errorMessageVi } from "@/api/errors";
import { CopyButton } from "@/components/CopyButton";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { formatVnd, shortItemLabels as labels } from "@/lib/items";
import { LABEL_VI, REQUEST_STATUS_VI } from "@/lib/sellerLabels";
import { useCreateOrder, useCreateTrialOrder, useOrderCodeSuggestion, useOrders, useProducts } from "@/queries/seller";
import { OrderForm } from "./OrderForm";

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
          <span className="flex items-center gap-2 text-sm">
            Mã đơn mới: <strong className="font-mono text-lg">{trial.data.order_code}</strong>
            <CopyButton text={trial.data.order_code}>Sao chép mã</CopyButton>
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
              <span className="text-slate-500">{formatVnd(o.order_value_vnd)}</span>
              <span className="ml-auto text-xs text-slate-500">{new Date(o.created_at).toLocaleString("vi-VN")}</span>
            </div>
            <ul className="pl-1">
              {o.items.map((i, n) => {
                const active = o.active_requests.find((r) => r.item_id === i.item_id);
                return (
                  <li key={i.item_id} className="flex justify-between gap-2">
                    <span>
                      {labels(o.items)[n]} · <span className="text-slate-500">{formatVnd(i.price_vnd)}</span>
                    </span>
                    <span className="text-slate-500">
                      {active ? (active.label ? LABEL_VI[active.label] : REQUEST_STATUS_VI[active.status]) : "Chưa có yêu cầu"}
                    </span>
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
