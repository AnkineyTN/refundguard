import type { Order } from "@refundguard/contracts/types";
import type { ReactNode } from "react";
import { Badge } from "@/components/ui/badge";
import { formatVnd, lineLabel } from "@/lib/items";

/**
 * Body of an order card shared by the "Đơn hàng" and "Yêu cầu hoàn hàng" tabs: code, trial badge and time on top, one
 * row per line ("Tên x3" with the line's value), and the order total at the bottom. `note` adds a text on the right of a line (the refund status,
 * shown on the requests tab only).
 */
export function OrderLines({ order, note }: { order: Order; note?: (item: Order["items"][number]) => ReactNode }) {
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono font-medium">{order.order_code}</span>
        {order.is_trial && <Badge variant="secondary">Đơn dùng thử</Badge>}
        <span className="ml-auto text-xs text-slate-500">{new Date(order.created_at).toLocaleString("vi-VN")}</span>
      </div>
      <ul className="pl-1">
        {order.items.map((i) => (
          <li key={i.item_id} className="flex flex-wrap justify-between gap-x-2" data-testid="order-line-row">
            <span>
              {lineLabel(i)} · <span className="text-slate-500">{formatVnd(i.line_value_vnd)}</span>
            </span>
            {note?.(i)}
          </li>
        ))}
      </ul>
      <p className="flex justify-between gap-2 border-t border-slate-100 pt-1 font-medium">
        <span>Tổng giá trị đơn</span>
        <span data-testid="order-value">{formatVnd(order.order_value_vnd)}</span>
      </p>
    </>
  );
}
