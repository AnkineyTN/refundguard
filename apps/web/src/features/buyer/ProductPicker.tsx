import type { BuyerOrderItem } from "@refundguard/contracts/types";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/** An order holds 1–10 items; the buyer picks the one the complaint is about (api.md §6 "Tra mã đơn" step 4). */
export function ProductPicker({ items, onPick }: { items: BuyerOrderItem[]; onPick: (productId: string) => void }) {
  const open = items.filter((p) => !p.has_active_request);
  const [picked, setPicked] = useState<string | null>(open.length === 1 ? open[0]!.product_id : null);
  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (picked) onPick(picked);
      }}
    >
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-medium text-slate-700">Chọn món bạn muốn khiếu nại</legend>
        {items.map((p) => (
          <label
            key={p.product_id}
            className={cn(
              "flex items-center gap-3 rounded-lg border p-3",
              p.has_active_request ? "cursor-not-allowed border-slate-200 bg-slate-50 opacity-60" : "cursor-pointer border-slate-300",
              picked === p.product_id && "border-slate-900 ring-2 ring-slate-200",
            )}
          >
            <input
              type="radio"
              name="product"
              className="size-4"
              value={p.product_id}
              disabled={p.has_active_request}
              checked={picked === p.product_id}
              onChange={() => setPicked(p.product_id)}
              aria-label={p.product_name}
            />
            {p.images[0] ? (
              <img src={p.images[0].url} alt="" className="size-16 rounded object-cover" />
            ) : (
              <div className="size-16 rounded bg-slate-100" />
            )}
            <span className="flex flex-col">
              <span className="font-medium">{p.product_name}</span>
              {p.has_active_request && <span className="text-xs text-slate-500">Món này đã gửi yêu cầu</span>}
            </span>
          </label>
        ))}
      </fieldset>
      <Button type="submit" size="lg" disabled={!picked}>
        Đúng món này
      </Button>
    </form>
  );
}
