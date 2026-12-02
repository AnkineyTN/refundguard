import type { Order, OrderCreateItem, OrderCreateRequest, Product } from "@refundguard/contracts/types";
import { useId, useState } from "react";
import { errorMessageVi, isApiError } from "@/api/errors";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input, Label, Select } from "@/components/ui/form";
import { clampQuantity, formatVnd, QUANTITY_MAX, QUANTITY_MIN, validPrice } from "@/lib/items";
import { getOrderDiscountMeta, saveOrderDiscountMeta, type OrderDiscountMeta } from "@/lib/orderDiscounts";

const MAX_LINES = 10;

interface Line {
  key: number;
  product_id: string;
  /** Digits typed in the quantity box; "" while the seller is retyping it. */
  quantity: string;
  /** Discount percentage (0–100) typed by the seller for this line; "" while retyping. */
  discountPct: string;
}

const digits = (s: string) => s.replace(/\D/g, "");
const qtyOf = (l: Line) => (l.quantity ? Number(l.quantity) : 0);
const clampPct = (n: number) => Math.min(100, Math.max(0, Math.trunc(n)));
const pctOf = (raw: string) => (raw ? clampPct(Number(raw)) : 0);

/**
 * Create or edit an order: a code and 1–10 lines, each a different product with a quantity (1–99) and an optional
 * discount percentage (default 0%), plus an order-level discount percentage (default 0%) in the summary.
 * Unit prices come from the product catalog (not directly editable) and are adjusted by the discounts on submit.
 */
export function OrderForm({
  products,
  suggestedCode = "",
  order,
  onSubmit,
  onCancel,
  pending,
  error,
}: {
  products: Product[];
  suggestedCode?: string;
  order?: Order;
  onSubmit: (body: OrderCreateRequest) => void;
  onCancel?: () => void;
  pending: boolean;
  error: unknown;
}) {
  const codeId = useId();
  const orderDiscountId = useId();
  const byId = (id: string) => products.find((p) => p.product_id === id);

  const existingMeta = order ? getOrderDiscountMeta(order.order_code) : null;
  const [code, setCode] = useState(order?.order_code ?? suggestedCode);
  const [nextKey, setNextKey] = useState(order ? order.items.length : 1);
  const [orderDiscountPct, setOrderDiscountPct] = useState(() => (existingMeta ? String(existingMeta.orderDiscountPct) : "0"));
  const [lines, setLines] = useState<Line[]>(() =>
    order
      ? order.items.map((i, key) => {
          const savedLine = existingMeta?.items[i.product_id];
          if (savedLine) {
            return { key, product_id: i.product_id, quantity: String(i.quantity), discountPct: String(savedLine.lineDiscountPct) };
          }
          const base = products.find((p) => p.product_id === i.product_id)?.price_vnd ?? i.price_vnd;
          const inferred = base > 0 && i.price_vnd < base ? clampPct(Math.round((1 - i.price_vnd / base) * 100)) : 0;
          return { key, product_id: i.product_id, quantity: String(i.quantity), discountPct: String(inferred) };
        })
      : products[0]
        ? [{ key: 0, product_id: products[0].product_id, quantity: "1", discountPct: "0" }]
        : [],
  );

  const normalized = code.replace(/\s+/g, "").toUpperCase();
  const orderPct = pctOf(orderDiscountPct);

  const basePriceOf = (l: Line) => byId(l.product_id)?.price_vnd ?? 0;
  const lineUnitPrice = (l: Line) => Math.round(basePriceOf(l) * (1 - pctOf(l.discountPct) / 100));
  const finalUnitPrice = (l: Line) => Math.round(basePriceOf(l) * (1 - pctOf(l.discountPct) / 100) * (1 - orderPct / 100));

  const lineSubtotal = (l: Line) => lineUnitPrice(l) * qtyOf(l);
  const subtotal = lines.reduce((sum, l) => sum + lineSubtotal(l), 0);
  const total = lines.reduce((sum, l) => sum + finalUnitPrice(l) * qtyOf(l), 0);

  const allValid = lines.length > 0 && lines.every((l) => byId(l.product_id) && validPrice(finalUnitPrice(l)) && qtyOf(l) >= QUANTITY_MIN);
  const unused = products.filter((p) => !lines.some((l) => l.product_id === p.product_id));
  const canAdd = lines.length < MAX_LINES && unused.length > 0;

  const addLine = () => {
    const first = unused[0];
    if (!first || lines.length >= MAX_LINES) return;
    setLines([...lines, { key: nextKey, product_id: first.product_id, quantity: "1", discountPct: "0" }]);
    setNextKey(nextKey + 1);
  };
  const update = (key: number, patch: Partial<Line>) => setLines(lines.map((l) => (l.key === key ? { ...l, ...patch } : l)));
  /** A typed quantity outside 1–99 snaps to the nearest limit as it is typed. */
  const typeQuantity = (key: number, raw: string) => {
    const d = digits(raw);
    update(key, { quantity: d ? String(clampQuantity(Number(d))) : "" });
  };
  const typeLineDiscount = (key: number, raw: string) => {
    const d = digits(raw);
    update(key, { discountPct: d ? String(clampPct(Number(d))) : "" });
  };
  const typeOrderDiscount = (raw: string) => {
    const d = digits(raw);
    setOrderDiscountPct(d ? String(clampPct(Number(d))) : "");
  };
  const step = (l: Line, by: 1 | -1) => update(l.key, { quantity: String(clampQuantity(qtyOf(l) + by)) });

  return (
    <form
      className="flex flex-col gap-3"
      data-testid={order ? "order-edit-form" : "order-form"}
      onSubmit={(e) => {
        e.preventDefault();
        if (!allValid || !normalized) return;
        const meta: OrderDiscountMeta = {
          orderDiscountPct: orderPct,
          items: Object.fromEntries(
            lines.map((l) => [l.product_id, { basePriceVnd: basePriceOf(l), lineDiscountPct: pctOf(l.discountPct) }]),
          ),
        };
        saveOrderDiscountMeta(normalized, meta);
        onSubmit({
          order_code: normalized,
          items: lines.map((l): OrderCreateItem => {
            const p = byId(l.product_id)!;
            const unit = finalUnitPrice(l);
            return { product_id: l.product_id, quantity: qtyOf(l), ...(unit === p.price_vnd ? {} : { price_vnd: unit }) };
          }),
        });
      }}
    >
      <Label htmlFor={codeId}>Mã đơn</Label>
      <Input id={codeId} value={code} readOnly={order !== undefined} onChange={(e) => setCode(e.target.value)} />
      {isApiError(error, "order_code_taken") && <p className="text-sm text-rose-600 dark:text-rose-400">Mã đơn đã có trong shop.</p>}
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-medium text-slate-700 dark:text-slate-300">
          Các sản phẩm trong đơn ({lines.length}/{MAX_LINES})
        </legend>
        {products.length === 0 && <p className="text-sm text-slate-500 dark:text-slate-400">Thêm sản phẩm ở tab Sản phẩm trước.</p>}
        {lines.map((l, n) => {
          const base = basePriceOf(l);
          const linePct = pctOf(l.discountPct);
          const unitAfterLine = lineUnitPrice(l);
          const finalUnit = finalUnitPrice(l);
          return (
            <div key={l.key} className="flex flex-col gap-2 rounded-xl border border-slate-200 bg-slate-50/60 p-2.5 dark:border-slate-800 dark:bg-slate-950/50" data-testid="order-line">
              <div className="flex flex-wrap items-center gap-2">
                <span className="w-6 text-sm font-medium text-slate-500 dark:text-slate-400">{n + 1}.</span>
                <Select
                  aria-label={`Sản phẩm dòng ${n + 1}`}
                  className="min-w-0 flex-1"
                  value={l.product_id}
                  onChange={(e) => update(l.key, { product_id: e.target.value, discountPct: "0" })}
                >
                  {products
                    .filter((p) => p.product_id === l.product_id || unused.includes(p))
                    .map((p) => (
                      <option key={p.product_id} value={p.product_id}>
                        {p.name}
                      </option>
                    ))}
                </Select>
                <Button type="button" variant="outline" size="sm" onClick={() => setLines(lines.filter((x) => x.key !== l.key))} aria-label={`Bỏ dòng ${n + 1}`}>
                  Bỏ
                </Button>
              </div>
              <div className="flex flex-wrap items-center gap-2 sm:gap-2.5 sm:pl-8">
                <div className="flex items-center gap-1">
                  <span className="mr-0.5 text-xs font-medium text-slate-500 dark:text-slate-400" aria-hidden>
                    Số lượng
                  </span>
                  <Button type="button" variant="outline" size="icon" aria-label={`Giảm số lượng dòng ${n + 1}`} disabled={qtyOf(l) <= QUANTITY_MIN} onClick={() => step(l, -1)}>
                    −
                  </Button>
                  <Input
                    aria-label={`Số lượng dòng ${n + 1}`}
                    inputMode="numeric"
                    className="w-16 text-center"
                    value={l.quantity}
                    onChange={(e) => typeQuantity(l.key, e.target.value)}
                    onBlur={() => l.quantity === "" && update(l.key, { quantity: String(QUANTITY_MIN) })}
                  />
                  <Button type="button" variant="outline" size="icon" aria-label={`Tăng số lượng dòng ${n + 1}`} disabled={qtyOf(l) >= QUANTITY_MAX} onClick={() => step(l, 1)}>
                    +
                  </Button>
                </div>
                <span className="text-sm text-slate-600 dark:text-slate-400">
                  ×{" "}
                  <span data-testid="line-unit-price" className="font-medium text-slate-800 dark:text-slate-200">
                    {formatVnd(base)}
                  </span>
                </span>
                <div className="flex items-center gap-1.5">
                  <span className="text-xs font-medium text-slate-500 dark:text-slate-400">Giảm</span>
                  <Input
                    aria-label={`Giảm giá dòng ${n + 1} (%)`}
                    inputMode="numeric"
                    className="h-8 w-16 text-center text-sm"
                    value={l.discountPct}
                    onChange={(e) => typeLineDiscount(l.key, e.target.value)}
                    onBlur={() => l.discountPct === "" && update(l.key, { discountPct: "0" })}
                  />
                  <span className="text-xs font-medium text-slate-500 dark:text-slate-400">%</span>
                </div>
                <span className="ml-auto text-sm text-slate-700 dark:text-slate-300">
                  {linePct > 0 && (
                    <span className="mr-1.5 text-xs text-emerald-600 dark:text-emerald-400">
                      ({formatVnd(unitAfterLine)}/sp)
                    </span>
                  )}
                  = <strong data-testid="line-total" className="text-slate-900 dark:text-slate-100">{formatVnd(lineSubtotal(l))}</strong>
                </span>
              </div>
              {!validPrice(finalUnit) && (
                <p className="text-xs text-rose-600 sm:pl-8 dark:text-rose-400">Giá sau giảm phải từ 1 ₫ tới 1.000.000.000 ₫.</p>
              )}
            </div>
          );
        })}
        <Button type="button" variant="outline" className="self-start" onClick={addLine} disabled={!canAdd}>
          Thêm sản phẩm
        </Button>
        {lines.length >= MAX_LINES && <p className="text-xs text-slate-500 dark:text-slate-400">Tối đa 10 sản phẩm mỗi đơn.</p>}
        {lines.length < MAX_LINES && products.length > 0 && unused.length === 0 && <p className="text-xs text-slate-500 dark:text-slate-400">Đã chọn hết sản phẩm của shop.</p>}
      </fieldset>

      <div className="flex flex-col gap-2 rounded-xl border border-slate-200/80 bg-slate-50/70 p-3 text-sm dark:border-slate-800 dark:bg-slate-900/60">
        <div className="flex items-center justify-between text-slate-600 dark:text-slate-400">
          <span>Tạm tính</span>
          <span data-testid="order-subtotal" className="font-medium text-slate-800 dark:text-slate-200">
            {formatVnd(subtotal)}
          </span>
        </div>
        <div className="flex items-center justify-between gap-2">
          <Label htmlFor={orderDiscountId} className="text-slate-600 dark:text-slate-400">
            Giảm giá đơn (%)
          </Label>
          <div className="flex items-center gap-1.5">
            <Input
              id={orderDiscountId}
              aria-label="Giảm giá đơn (%)"
              inputMode="numeric"
              className="h-8 w-16 text-center text-sm"
              value={orderDiscountPct}
              onChange={(e) => typeOrderDiscount(e.target.value)}
              onBlur={() => orderDiscountPct === "" && setOrderDiscountPct("0")}
            />
            <span className="text-xs font-medium text-slate-500 dark:text-slate-400">%</span>
          </div>
        </div>
        <div className="flex items-center justify-between border-t border-slate-200/80 pt-2 dark:border-slate-800">
          <span className="font-semibold text-slate-900 dark:text-slate-100">Giá đơn</span>
          <strong data-testid="order-total" className="text-base text-indigo-600 dark:text-indigo-400">
            {formatVnd(total)}
          </strong>
        </div>
      </div>

      {error != null && !isApiError(error, "order_code_taken") && !isApiError(error, "order_has_requests") && <Alert tone="error">{errorMessageVi(error)}</Alert>}
      <div className="flex gap-2">
        <Button type="submit" disabled={pending || !allValid || !normalized}>
          {order ? "Lưu thay đổi" : "Tạo đơn"}
        </Button>
        {onCancel && (
          <Button type="button" variant="outline" onClick={onCancel} disabled={pending}>
            Hủy
          </Button>
        )}
      </div>
    </form>
  );
}
