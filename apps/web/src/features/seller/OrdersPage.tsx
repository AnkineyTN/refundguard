import type { Order, Product } from "@refundguard/contracts/types";
import { useState } from "react";
import { Link } from "react-router";
import { errorMessageVi, isApiError } from "@/api/errors";
import { CopyButton } from "@/components/CopyButton";
import { Alert } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { NOT_FOUND_VI, SearchBox } from "@/components/SearchBox";
import { deleteOrderDiscountMeta } from "@/lib/orderDiscounts";
import { matchOrderCode } from "@/lib/search";
import { useCreateOrder, useCreateTrialOrder, useDeleteOrder, useOrderCodeSuggestion, useOrders, useProducts, useUpdateOrder } from "@/queries/seller";
import { OrderForm } from "./OrderForm";
import { OrderLines } from "./OrderLines";

export const ORDER_LOCKED_VI = "Đơn đã có yêu cầu hoàn hàng nên không sửa hay xóa được.";

/** One order: its lines and totals, then Sửa and Xóa (locked once the order has had a request, docs/11-ui-changes.md §3.2). */
function OrderCard({ order, products }: { order: Order; products: Product[] }) {
  const [editing, setEditing] = useState(false);
  const update = useUpdateOrder();
  const del = useDeleteOrder();
  const locked = order.has_requests;
  const error = update.error ?? del.error;
  return (
    <Card data-testid={`order-card-${order.order_code}`}>
      <CardContent className="flex flex-col gap-2 pt-4 text-sm">
        <OrderLines order={order} products={products} />
        {editing && !locked ? (
          <OrderForm
            products={products}
            order={order}
            pending={update.isPending}
            error={update.error}
            onCancel={() => setEditing(false)}
            onSubmit={(body) => update.mutate({ order_code: order.order_code, body: { items: body.items } }, { onSuccess: () => setEditing(false) })}
          />
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            <Link className={buttonVariants({ variant: "outline", size: "sm" })} to={`/seller/orders/${encodeURIComponent(order.order_code)}`}>
              Xem chi tiết
            </Link>
            <Button
              variant="outline"
              size="sm"
              disabled={locked || del.isPending || products.length === 0}
              onClick={() => {
                update.reset();
                setEditing(true);
              }}
            >
              Sửa
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={locked || del.isPending}
              onClick={() => {
                if (window.confirm("Xóa đơn này? Không hoàn tác được.")) {
                  del.mutate(order.order_code, { onSuccess: () => deleteOrderDiscountMeta(order.order_code) });
                }
              }}
            >
              Xóa
            </Button>
            {locked && <span className="text-xs text-slate-500 dark:text-slate-400">{ORDER_LOCKED_VI}</span>}
          </div>
        )}
        {error != null && (isApiError(error, "order_has_requests") ? <Alert tone="warning">{ORDER_LOCKED_VI}</Alert> : !editing && <Alert tone="error">{errorMessageVi(error)}</Alert>)}
      </CardContent>
    </Card>
  );
}

/** "Đơn hàng": create orders and keep the list; refund status of the lines lives in the requests tab. */
export default function OrdersPage() {
  const orders = useOrders();
  const products = useProducts();
  const suggestion = useOrderCodeSuggestion();
  const create = useCreateOrder();
  const trial = useCreateTrialOrder();
  const [query, setQuery] = useState("");
  const all = orders.data?.items ?? [];
  const found = all.filter((o) => matchOrderCode(o.order_code, query));
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-indigo-200/70 bg-indigo-50/60 p-3 dark:border-indigo-900/50 dark:bg-indigo-950/30">
        <Button onClick={() => trial.mutate()} disabled={trial.isPending}>
          Tạo đơn dùng thử
        </Button>
        {trial.data && (
          <span className="animate-pop-in flex items-center gap-2 text-sm text-slate-700 dark:text-slate-300">
            Mã đơn mới: <strong className="font-mono text-lg text-indigo-700 dark:text-indigo-300">{trial.data.order_code}</strong>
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
      <SearchBox value={query} onChange={setQuery} placeholder="Tìm theo mã đơn" />
      {all.length > 0 && found.length === 0 && <p className="p-6 text-center text-sm text-slate-500 dark:text-slate-400">{NOT_FOUND_VI}</p>}
      <div className="grid items-start gap-4 md:grid-cols-2">
        {found.map((o) => (
          <OrderCard key={o.order_code} order={o} products={products.data?.items ?? []} />
        ))}
      </div>
    </div>
  );
}
