import type { BuyerOrderItem, BuyerRequestItem } from "@refundguard/contracts/types";
import { Label, Textarea } from "@/components/ui/form";
import { formatVnd, lineLabel } from "@/lib/items";
import { getOrderDiscountMeta } from "@/lib/orderDiscounts";
import { cn } from "@/lib/utils";

export const COMPLAINT_MIN = 5;
export const COMPLAINT_MAX = 1000;

export const COMPLAINT_PRESETS = [
  { label: "Hư hỏng / vỡ / rách", text: "Sản phẩm bị hư hỏng, vỡ hoặc rách." },
  { label: "Sai màu sắc", text: "Sản phẩm giao sai màu so với mô tả." },
  { label: "Sai kích cỡ", text: "Sản phẩm giao sai kích cỡ." },
  { label: "Sai mẫu", text: "Shop giao sai mẫu so với đơn đặt." },
  { label: "Thiếu hàng / phụ kiện", text: "Shop giao thiếu sản phẩm hoặc thiếu phụ kiện." },
  { label: "Không hoạt động", text: "Sản phẩm bị lỗi kỹ thuật, không hoạt động bình thường." },
] as const;

/**
 * The order lines as checkboxes (docs/11-ui-changes.md §4.1): one row per product with its quantity, "Bánh x3". Ticking a
 * product shows its own complaint box right under it, and, for a quantity above 1, the note that one photo covers
 * them all; a line with has_active_request is dimmed and cannot be picked. `value` maps item_id → complaint text.
 */
export function ItemPicker({
  items,
  orderCode,
  value,
  onChange,
}: {
  items: BuyerOrderItem[];
  orderCode?: string;
  value: Record<string, string>;
  onChange: (next: Record<string, string>) => void;
}) {
  const meta = orderCode ? getOrderDiscountMeta(orderCode) : null;
  const toggle = (id: string) => {
    const next = { ...value };
    if (id in next) delete next[id];
    else next[id] = "";
    onChange(next);
  };
  return (
    <fieldset className="flex flex-col gap-2.5">
      <legend className="mb-1 text-sm font-medium text-slate-700 dark:text-slate-300">Chọn các món bạn muốn khiếu nại</legend>
      {items.map((p) => {
        const picked = p.item_id in value;
        const text = value[p.item_id] ?? "";
        const saved = meta?.items[p.product_id];
        const baseUnit = saved?.basePriceVnd ?? p.price_vnd;
        const linePct = saved?.lineDiscountPct ?? 0;
        const displayUnit = saved ? Math.round(baseUnit * (1 - linePct / 100)) : p.price_vnd;
        return (
          <div
            key={p.item_id}
            className={cn(
              "flex flex-col gap-2.5 rounded-xl border p-3 transition-all duration-200",
              p.has_active_request
                ? "border-slate-200 bg-slate-50 opacity-60 dark:border-slate-800 dark:bg-slate-900/40"
                : "border-slate-200 bg-white hover:border-indigo-300 dark:border-slate-700/80 dark:bg-slate-900/60 dark:hover:border-indigo-500/50",
              picked && "border-indigo-500 bg-indigo-50/40 ring-2 ring-indigo-500/20 dark:border-indigo-400 dark:bg-indigo-950/30 dark:ring-indigo-400/20",
            )}
          >
            <label className={cn("flex items-center gap-3", p.has_active_request ? "cursor-not-allowed" : "cursor-pointer")}>
              <input
                type="checkbox"
                className="size-4 accent-indigo-600"
                disabled={p.has_active_request}
                checked={picked}
                onChange={() => toggle(p.item_id)}
                aria-label={p.product_name}
              />
              {p.images[0] ? (
                <img src={p.images[0].url} alt="" className="size-16 rounded-lg border border-slate-200 object-cover shadow-2xs dark:border-slate-700" />
              ) : (
                <div className="size-16 rounded-lg bg-slate-100 dark:bg-slate-800" />
              )}
              <span className="flex flex-col">
                <span className="font-semibold text-slate-900 dark:text-slate-100">{lineLabel(p)}</span>
                <span className="flex flex-wrap items-center gap-1.5 text-sm font-medium text-indigo-600 dark:text-indigo-400">
                  <span data-testid={`item-unit-price-${p.item_id}`}>{formatVnd(displayUnit)}</span>
                  {p.quantity > 1 && <span className="font-normal text-slate-500 dark:text-slate-400"> / chiếc</span>}
                  {linePct > 0 && (
                    <>
                      <span className="text-xs font-normal text-slate-400 line-through">{formatVnd(baseUnit)}</span>
                      <span className="rounded bg-emerald-100 px-1.5 py-0.5 text-[11px] font-semibold text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300">
                        -{linePct}%
                      </span>
                    </>
                  )}
                </span>
                {p.has_active_request && <span className="text-xs text-slate-500 dark:text-slate-400">Món này đã gửi yêu cầu</span>}
              </span>
            </label>
            {picked && p.quantity > 1 && (
              <p
                className="animate-fade-in rounded-lg border border-sky-200/80 bg-sky-50 px-3 py-2 text-sm text-sky-950 dark:border-sky-800/60 dark:bg-sky-950/50 dark:text-sky-200"
                data-testid={`quantity-note-${p.item_id}`}
              >
                Bạn chỉ cần chụp 1 chiếc bị lỗi. Nếu được chấp nhận, cả {p.quantity} chiếc {p.product_name} sẽ được hoàn.
              </p>
            )}
            {picked && (
              <div className="animate-fade-in flex flex-col gap-1.5">
                <Label htmlFor={`complaint-${p.item_id}`}>Món này gặp vấn đề gì?</Label>
                <div className="flex flex-wrap gap-1.5" role="group" aria-label={`Gợi ý lỗi cho ${p.product_name}`}>
                  {COMPLAINT_PRESETS.map((preset) => {
                    const active = text.trim() === preset.text;
                    return (
                      <button
                        key={preset.label}
                        type="button"
                        aria-pressed={active}
                        onClick={() => onChange({ ...value, [p.item_id]: preset.text })}
                        className={cn(
                          "cursor-pointer rounded-full border px-2.5 py-1 text-xs font-medium transition-all duration-150",
                          active
                            ? "border-indigo-500 bg-indigo-600 text-white shadow-2xs dark:border-indigo-400 dark:bg-indigo-500"
                            : "border-slate-200 bg-white text-slate-700 hover:border-indigo-300 hover:bg-indigo-50/70 hover:text-indigo-700 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:border-indigo-500/50 dark:hover:bg-indigo-950/50 dark:hover:text-indigo-300",
                        )}
                      >
                        {preset.label}
                      </button>
                    );
                  })}
                </div>
                <Textarea
                  id={`complaint-${p.item_id}`}
                  maxLength={COMPLAINT_MAX}
                  placeholder="Mô tả lỗi: vỡ, rách, sai màu, sai cỡ, thiếu món…"
                  value={text}
                  onChange={(e) => onChange({ ...value, [p.item_id]: e.target.value })}
                />
                {text.length > 0 && text.trim().length < COMPLAINT_MIN && <p className="text-xs text-rose-600 dark:text-rose-400">Viết ít nhất {COMPLAINT_MIN} ký tự.</p>}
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
