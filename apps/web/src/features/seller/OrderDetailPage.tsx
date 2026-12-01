import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { errorMessageVi, isApiError } from "@/api/errors";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { LineName } from "@/components/LineName";
import { formatVnd } from "@/lib/items";
import { deleteOrderDiscountMeta, getOrderDiscountMeta } from "@/lib/orderDiscounts";
import { useDeleteOrder, useOrders, useProducts, useUpdateOrder } from "@/queries/seller";
import { OrderForm } from "./OrderForm";
import { ORDER_LOCKED_VI } from "./OrdersPage";

/** Seller order detail page: original prices, per-item discounts, order-level voucher/discount, and edit/delete. */
export default function OrderDetailPage() {
  const { orderCode = "" } = useParams();
  const navigate = useNavigate();
  const orders = useOrders();
  const products = useProducts();
  const update = useUpdateOrder();
  const del = useDeleteOrder();
  const [editing, setEditing] = useState(false);

  if (orders.isPending || products.isPending) return <p className="p-6 text-center text-sm text-slate-500 dark:text-slate-400">Đang tải…</p>;
  if (orders.isError) return <Alert tone="error">{errorMessageVi(orders.error)}</Alert>;

  const order = orders.data?.items.find((o) => o.order_code === orderCode);
  if (!order) {
    return (
      <div className="flex flex-col gap-3">
        <Link to="/seller/orders" className="w-fit text-sm font-medium text-indigo-600 underline-offset-4 hover:underline dark:text-indigo-400">
          ← Danh sách đơn hàng
        </Link>
        <Alert tone="error">Không tìm thấy đơn hàng {orderCode}.</Alert>
      </div>
    );
  }

  const productList = products.data?.items ?? [];
  const meta = getOrderDiscountMeta(order.order_code);
  const locked = order.has_requests;
  const error = update.error ?? del.error;

  const lineDetails = order.items.map((item) => {
    const productPrice = productList.find((p) => p.product_id === item.product_id)?.price_vnd;
    const saved = meta?.items[item.product_id];
    const baseUnit = productPrice ?? saved?.basePriceVnd ?? item.price_vnd;
    const linePct =
      saved?.lineDiscountPct ??
      (meta ? 0 : baseUnit > 0 && item.price_vnd < baseUnit ? Math.round((1 - item.price_vnd / baseUnit) * 100) : 0);
    const unitAfterLine = Math.round(baseUnit * (1 - linePct / 100));
    return {
      item,
      baseUnit,
      linePct,
      unitAfterLine,
      baseLineTotal: baseUnit * item.quantity,
      afterLineTotal: unitAfterLine * item.quantity,
    };
  });

  const originalTotal = lineDetails.reduce((s, d) => s + d.baseLineTotal, 0);
  const afterLineTotal = lineDetails.reduce((s, d) => s + d.afterLineTotal, 0);
  const lineDiscountSavings = Math.max(0, originalTotal - afterLineTotal);
  const orderDiscountPct = meta?.orderDiscountPct ?? 0;
  const orderDiscountSavings = Math.max(0, afterLineTotal - order.order_value_vnd);

  return (
    <div className="animate-fade-in flex flex-col gap-4">
      <Link to="/seller/orders" className="w-fit text-sm font-medium text-indigo-600 underline-offset-4 hover:underline dark:text-indigo-400">
        ← Danh sách đơn hàng
      </Link>
      <Card>
        <CardHeader>
          <CardTitle className="flex flex-wrap items-center gap-2 text-lg">
            Chi tiết đơn <span className="font-mono">{order.order_code}</span>
            {order.is_trial && <Badge variant="secondary">Đơn dùng thử</Badge>}
            {locked ? <Badge variant="warning">Đã có yêu cầu hoàn hàng</Badge> : <Badge variant="outline">Chưa có yêu cầu</Badge>}
            <span className="ml-auto text-xs font-normal text-slate-500 dark:text-slate-400">
              Tạo lúc {new Date(order.created_at).toLocaleString("vi-VN")}
            </span>
          </CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-4 text-sm">
          {editing && !locked ? (
            <OrderForm
              products={productList}
              order={order}
              pending={update.isPending}
              error={update.error}
              onCancel={() => setEditing(false)}
              onSubmit={(body) => update.mutate({ order_code: order.order_code, body: { items: body.items } }, { onSuccess: () => setEditing(false) })}
            />
          ) : (
            <>
              <div className="flex flex-col divide-y divide-slate-200/70 overflow-hidden rounded-xl border border-slate-200/80 dark:divide-slate-800 dark:border-slate-800">
                {lineDetails.map(({ item, baseUnit, linePct, unitAfterLine, baseLineTotal, afterLineTotal: lineAfter }) => (
                  <div key={item.item_id} className="flex flex-wrap items-center justify-between gap-2 p-3" data-testid="detail-line">
                    <div className="flex flex-col gap-0.5">
                      <LineName line={item} className="font-semibold text-slate-900 dark:text-slate-100" />
                      <span className="text-xs text-slate-500 dark:text-slate-400">
                        Giá gốc: {formatVnd(baseUnit)} / chiếc
                        {linePct > 0 && (
                          <span className="ml-2 text-emerald-600 dark:text-emerald-400">
                            · Giảm {linePct}% → {formatVnd(unitAfterLine)} / chiếc
                          </span>
                        )}
                      </span>
                    </div>
                    <div className="text-right">
                      {linePct > 0 ? (
                        <>
                          <div className="text-xs text-slate-400 line-through">{formatVnd(baseLineTotal)}</div>
                          <div className="font-semibold text-slate-900 dark:text-slate-100">{formatVnd(lineAfter)}</div>
                        </>
                      ) : (
                        <div className="font-semibold text-slate-900 dark:text-slate-100">{formatVnd(baseLineTotal)}</div>
                      )}
                    </div>
                  </div>
                ))}
              </div>

              <div className="flex flex-col gap-2 rounded-xl border border-slate-200/80 bg-slate-50/70 p-3.5 dark:border-slate-800 dark:bg-slate-900/60">
                <div className="flex justify-between text-slate-600 dark:text-slate-400">
                  <span>Tổng giá gốc sản phẩm</span>
                  <span data-testid="detail-original-total">{formatVnd(originalTotal)}</span>
                </div>
                {lineDiscountSavings > 0 && (
                  <div className="flex justify-between text-emerald-600 dark:text-emerald-400">
                    <span>Khuyến mãi từng sản phẩm</span>
                    <span>-{formatVnd(lineDiscountSavings)}</span>
                  </div>
                )}
                {(orderDiscountPct > 0 || orderDiscountSavings > 0) && (
                  <div className="flex justify-between text-emerald-600 dark:text-emerald-400">
                    <span>Voucher / Giảm giá đơn {orderDiscountPct > 0 ? `(${orderDiscountPct}%)` : ""}</span>
                    <span>-{formatVnd(orderDiscountSavings)}</span>
                  </div>
                )}
                <div className="flex justify-between border-t border-slate-200/80 pt-2 text-base font-semibold text-slate-900 dark:border-slate-800 dark:text-slate-100">
                  <span>Tổng giá trị đơn</span>
                  <span className="text-indigo-600 dark:text-indigo-400" data-testid="detail-order-value">
                    {formatVnd(order.order_value_vnd)}
                  </span>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={locked || del.isPending || productList.length === 0}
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
                      del.mutate(order.order_code, {
                        onSuccess: () => {
                          deleteOrderDiscountMeta(order.order_code);
                          navigate("/seller/orders", { replace: true });
                        },
                      });
                    }
                  }}
                >
                  Xóa
                </Button>
                {locked && <span className="text-xs text-slate-500 dark:text-slate-400">{ORDER_LOCKED_VI}</span>}
              </div>
            </>
          )}
          {error != null && (isApiError(error, "order_has_requests") ? <Alert tone="warning">{ORDER_LOCKED_VI}</Alert> : !editing && <Alert tone="error">{errorMessageVi(error)}</Alert>)}
        </CardContent>
      </Card>
    </div>
  );
}
