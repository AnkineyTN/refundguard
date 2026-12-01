import type { Order, Product } from "@refundguard/contracts/types";
import type { ReactNode } from "react";
import { Badge } from "@/components/ui/badge";
import { LineName } from "@/components/LineName";
import { formatVnd } from "@/lib/items";
import { getOrderDiscountMeta } from "@/lib/orderDiscounts";

/**
 * Body of an order card shared by the "Đơn hàng" and "Yêu cầu hoàn hàng" tabs: code, trial badge and time on top, one
 * row per line (name, quantity tag, original line value), and the discounted order total at the bottom.
 */
export function OrderLines({
  order,
  products,
  note,
}: {
  order: Order;
  products?: Product[];
  note?: (item: Order["items"][number]) => ReactNode;
}) {
  const meta = getOrderDiscountMeta(order.order_code);
  const baseLineValue = (i: Order["items"][number]) => {
    const productPrice = products?.find((p) => p.product_id === i.product_id)?.price_vnd;
    const savedBase = meta?.items[i.product_id]?.basePriceVnd;
    const unit = productPrice ?? savedBase ?? i.price_vnd;
    return unit * i.quantity;
  };
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <span className="rounded-lg bg-slate-100 px-2 py-0.5 font-mono font-semibold text-slate-900 dark:bg-slate-800 dark:text-slate-100">
          {order.order_code}
        </span>
        {order.is_trial && <Badge variant="secondary">Đơn dùng thử</Badge>}
        <span className="ml-auto text-xs text-slate-500 dark:text-slate-400">{new Date(order.created_at).toLocaleString("vi-VN")}</span>
      </div>
      <ul className="space-y-1 pl-1">
        {order.items.map((i) => (
          <li key={i.item_id} className="flex flex-wrap justify-between gap-x-2" data-testid="order-line-row">
            <span className="inline-flex flex-wrap items-center gap-1.5 text-slate-800 dark:text-slate-200">
              <LineName line={i} /> <span className="text-slate-500 dark:text-slate-400">· {formatVnd(baseLineValue(i))}</span>
            </span>
            {note?.(i)}
          </li>
        ))}
      </ul>
      <p className="flex justify-between gap-2 border-t border-slate-200/70 pt-2 font-semibold text-slate-900 dark:border-slate-800 dark:text-slate-100">
        <span>Tổng giá trị đơn</span>
        <span className="text-indigo-600 dark:text-indigo-400" data-testid="order-value">
          {formatVnd(order.order_value_vnd)}
        </span>
      </p>
    </>
  );
}
