import type { BuyerOrderItem, BuyerRequestItem } from "@refundguard/contracts/types";
import { Label, Textarea } from "@/components/ui/form";
import { formatVnd, lineLabel } from "@/lib/items";
import { cn } from "@/lib/utils";

export const COMPLAINT_MIN = 5;
export const COMPLAINT_MAX = 1000;

/**
 * The order lines as checkboxes (docs/11-ui-changes.md §4.1): one row per product with its quantity, "Bánh x3". Ticking a
 * product shows its own complaint box right under it, and, for a quantity above 1, the note that one photo covers
 * them all; a line with has_active_request is dimmed and cannot be picked. `value` maps item_id → complaint text.
 */
export function ItemPicker({
  items,
  value,
  onChange,
}: {
  items: BuyerOrderItem[];
  value: Record<string, string>;
  onChange: (next: Record<string, string>) => void;
}) {
  const toggle = (id: string) => {
    const next = { ...value };
    if (id in next) delete next[id];
    else next[id] = "";
    onChange(next);
  };
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1 text-sm font-medium text-slate-700">Chọn các món bạn muốn khiếu nại</legend>
      {items.map((p) => {
        const picked = p.item_id in value;
        const text = value[p.item_id] ?? "";
        return (
          <div
            key={p.item_id}
            className={cn(
              "flex flex-col gap-2 rounded-lg border p-3",
              p.has_active_request ? "border-slate-200 bg-slate-50 opacity-60" : "border-slate-300",
              picked && "border-slate-900 ring-2 ring-slate-200",
            )}
          >
            <label className={cn("flex items-center gap-3", p.has_active_request ? "cursor-not-allowed" : "cursor-pointer")}>
              <input
                type="checkbox"
                className="size-4"
                disabled={p.has_active_request}
                checked={picked}
                onChange={() => toggle(p.item_id)}
                aria-label={p.product_name}
              />
              {p.images[0] ? <img src={p.images[0].url} alt="" className="size-16 rounded object-cover" /> : <div className="size-16 rounded bg-slate-100" />}
              <span className="flex flex-col">
                <span className="font-medium">{lineLabel(p)}</span>
                <span className="text-sm text-slate-600">{formatVnd(p.price_vnd)}{p.quantity > 1 && ` / chiếc`}</span>
                {p.has_active_request && <span className="text-xs text-slate-500">Món này đã gửi yêu cầu</span>}
              </span>
            </label>
            {picked && p.quantity > 1 && (
              <p className="rounded-md bg-sky-50 px-3 py-2 text-sm text-sky-950" data-testid={`quantity-note-${p.item_id}`}>
                Bạn chỉ cần chụp 1 chiếc bị lỗi. Nếu được chấp nhận, cả {p.quantity} chiếc {p.product_name} sẽ được hoàn.
              </p>
            )}
            {picked && (
              <div className="flex flex-col gap-1">
                <Label htmlFor={`complaint-${p.item_id}`}>Món này gặp vấn đề gì?</Label>
                <Textarea
                  id={`complaint-${p.item_id}`}
                  maxLength={COMPLAINT_MAX}
                  placeholder="Mô tả lỗi: vỡ, rách, sai màu, sai cỡ, thiếu món…"
                  value={text}
                  onChange={(e) => onChange({ ...value, [p.item_id]: e.target.value })}
                />
                {text.length > 0 && text.trim().length < COMPLAINT_MIN && <p className="text-xs text-red-600">Viết ít nhất {COMPLAINT_MIN} ký tự.</p>}
              </div>
            )}
          </div>
        );
      })}
    </fieldset>
  );
}

/** The picked lines in order-line order, ready for BuyerRequestCreate.items; null while a complaint is too short. */
export function pickedItems(items: BuyerOrderItem[], value: Record<string, string>): BuyerRequestItem[] | null {
  const out = items.filter((i) => i.item_id in value).map((i) => ({ item_id: i.item_id, complaint_text: value[i.item_id]!.trim() }));
  if (out.length === 0 || out.some((i) => i.complaint_text.length < COMPLAINT_MIN)) return null;
  return out;
}
