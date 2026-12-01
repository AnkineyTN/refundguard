import type { Order, OrderCreateItem, OrderCreateRequest, Product } from "@refundguard/contracts/types";
import { useId, useState } from "react";
import { errorMessageVi, isApiError } from "@/api/errors";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input, Label, Select } from "@/components/ui/form";
import { clampQuantity, formatVnd, QUANTITY_MAX, QUANTITY_MIN, validPrice } from "@/lib/items";

const MAX_LINES = 10;

interface Line {
  key: number;
  product_id: string;
  /** Digits typed in the quantity box; "" while the seller is retyping it. */
  quantity: string;
  /** Digits typed by the seller; starts at the product's price. */
  price: string;
}

const digits = (s: string) => s.replace(/\D/g, "");
const qtyOf = (l: Line) => (l.quantity ? Number(l.quantity) : 0);

/**
 * Create or edit an order (docs/11-ui-changes.md §3.2): a code and 1–10 lines, each a different product with a
 * quantity (1–99) and the price of one unit (starts at the product's price, editable). Passing `order` edits it: the
 * code is shown but cannot change, and the lines start as the order's. The totals are shown for reference only: the
 * server computes them.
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
  const [code, setCode] = useState(order?.order_code ?? suggestedCode);
  const [nextKey, setNextKey] = useState(order ? order.items.length : 1);
  const [lines, setLines] = useState<Line[]>(() =>
    order
      ? order.items.map((i, key) => ({ key, product_id: i.product_id, quantity: String(i.quantity), price: String(i.price_vnd) }))
      : products[0]
        ? [{ key: 0, product_id: products[0].product_id, quantity: "1", price: String(products[0].price_vnd) }]
        : [],
  );
  const byId = (id: string) => products.find((p) => p.product_id === id);
  const normalized = code.replace(/\s+/g, "").toUpperCase();
  const prices = lines.map((l) => Number(digits(l.price)));
  const allValid = lines.length > 0 && lines.every((l, n) => byId(l.product_id) && validPrice(prices[n]!) && qtyOf(l) >= QUANTITY_MIN);
  const lineTotal = (n: number) => (Number.isFinite(prices[n]!) ? prices[n]! : 0) * qtyOf(lines[n]!);
  const total = lines.reduce((sum, _, n) => sum + lineTotal(n), 0);
  const unused = products.filter((p) => !lines.some((l) => l.product_id === p.product_id));
  const canAdd = lines.length < MAX_LINES && unused.length > 0;

  const addLine = () => {
    const first = unused[0];
    if (!first || lines.length >= MAX_LINES) return;
    setLines([...lines, { key: nextKey, product_id: first.product_id, quantity: "1", price: String(first.price_vnd) }]);
    setNextKey(nextKey + 1);
  };
  const update = (key: number, patch: Partial<Line>) => setLines(lines.map((l) => (l.key === key ? { ...l, ...patch } : l)));
  /** A typed quantity outside 1–99 snaps to the nearest limit as it is typed. */
  const typeQuantity = (key: number, raw: string) => {
    const d = digits(raw);
    update(key, { quantity: d ? String(clampQuantity(Number(d))) : "" });
  };
  const step = (l: Line, by: 1 | -1) => update(l.key, { quantity: String(clampQuantity(qtyOf(l) + by)) });

  return (
    <form
      className="flex flex-col gap-3"
      data-testid={order ? "order-edit-form" : "order-form"}
      onSubmit={(e) => {
        e.preventDefault();
        if (!allValid || !normalized) return;
        onSubmit({
          order_code: normalized,
          items: lines.map((l, n): OrderCreateItem => {
            const p = byId(l.product_id)!;
            return { product_id: l.product_id, quantity: qtyOf(l), ...(prices[n] === p.price_vnd ? {} : { price_vnd: prices[n]! }) };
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
        {lines.map((l, n) => (
          <div key={l.key} className="flex flex-col gap-1.5 rounded-xl border border-slate-200 bg-slate-50/60 p-2.5 dark:border-slate-800 dark:bg-slate-950/50" data-testid="order-line">
            <div className="flex flex-wrap items-center gap-2">
              <span className="w-6 text-sm font-medium text-slate-500 dark:text-slate-400">{n + 1}.</span>
              <Select
                aria-label={`Sản phẩm dòng ${n + 1}`}
                className="min-w-0 flex-1"
                value={l.product_id}
                onChange={(e) => update(l.key, { product_id: e.target.value, price: String(byId(e.target.value)?.price_vnd ?? "") })}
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
            <div className="flex flex-wrap items-center gap-2 pl-8">
              <div className="flex items-center gap-1">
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
              <span className="text-sm text-slate-500">x giá</span>
              <Input aria-label={`Giá dòng ${n + 1}`} inputMode="numeric" className="w-32" value={l.price} onChange={(e) => update(l.key, { price: digits(e.target.value) })} />
              <span className="text-sm">
                = <strong data-testid="line-total">{formatVnd(lineTotal(n))}</strong>
              </span>
            </div>
            {!validPrice(prices[n]!) && <p className="pl-8 text-xs text-red-600">Giá từ 1 ₫ tới 1.000.000.000 ₫.</p>}
          </div>
        ))}
        <Button type="button" variant="outline" className="self-start" onClick={addLine} disabled={!canAdd}>
          Thêm sản phẩm
        </Button>
        {lines.length >= MAX_LINES && <p className="text-xs text-slate-500">Tối đa 10 sản phẩm mỗi đơn.</p>}
        {lines.length < MAX_LINES && products.length > 0 && unused.length === 0 && <p className="text-xs text-slate-500">Đã chọn hết sản phẩm của shop.</p>}
      </fieldset>
      <p className="text-sm">
        Giá đơn: <strong data-testid="order-total">{formatVnd(total)}</strong> <span className="text-slate-500">(tổng thành tiền các dòng)</span>
      </p>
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
