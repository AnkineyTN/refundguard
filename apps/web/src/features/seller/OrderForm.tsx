import type { OrderCreateRequest, Product } from "@refundguard/contracts/types";
import { useState } from "react";
import { errorMessageVi, isApiError } from "@/api/errors";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input, Label, Select } from "@/components/ui/form";
import { formatVnd, validPrice } from "@/lib/items";

const MAX_LINES = 10;

interface Line {
  key: number;
  product_id: string;
  /** Digits typed by the seller; starts at the product's price. */
  price: string;
}

const digits = (s: string) => s.replace(/\D/g, "");

/**
 * New order (docs/10-web-guide.md §4.3): a code (pre-filled with the server's suggestion) and 1–10 lines. Each line
 * is one unit of a product, the same product allowed on several lines; its price starts at the product's price
 * and can be edited. The total is shown for reference only: the server computes it.
 */
export function OrderForm({
  products,
  suggestedCode,
  onSubmit,
  pending,
  error,
}: {
  products: Product[];
  suggestedCode: string;
  onSubmit: (body: OrderCreateRequest) => void;
  pending: boolean;
  error: unknown;
}) {
  const [code, setCode] = useState(suggestedCode);
  const [nextKey, setNextKey] = useState(1);
  const [lines, setLines] = useState<Line[]>(() => (products[0] ? [{ key: 0, product_id: products[0].product_id, price: String(products[0].price_vnd) }] : []));
  const byId = (id: string) => products.find((p) => p.product_id === id);
  const normalized = code.replace(/\s+/g, "").toUpperCase();
  const prices = lines.map((l) => Number(digits(l.price)));
  const allValid = lines.length > 0 && lines.every((l, n) => byId(l.product_id) && validPrice(prices[n]!));
  const total = prices.reduce((s, p) => s + (Number.isFinite(p) ? p : 0), 0);

  const addLine = () => {
    const first = products[0];
    if (!first || lines.length >= MAX_LINES) return;
    setLines([...lines, { key: nextKey, product_id: first.product_id, price: String(first.price_vnd) }]);
    setNextKey(nextKey + 1);
  };
  const update = (key: number, patch: Partial<Line>) => setLines(lines.map((l) => (l.key === key ? { ...l, ...patch } : l)));

  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (!allValid || !normalized) return;
        onSubmit({
          order_code: normalized,
          items: lines.map((l, n) => {
            const p = byId(l.product_id)!;
            return prices[n] === p.price_vnd ? { product_id: l.product_id } : { product_id: l.product_id, price_vnd: prices[n]! };
          }),
        });
      }}
    >
      <Label htmlFor="order-code">Mã đơn</Label>
      <Input id="order-code" value={code} onChange={(e) => setCode(e.target.value)} />
      {isApiError(error, "order_code_taken") && <p className="text-sm text-red-600">Mã đơn đã có trong shop.</p>}
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-medium text-slate-700">
          Các món trong đơn ({lines.length}/{MAX_LINES})
        </legend>
        {products.length === 0 && <p className="text-sm text-slate-500">Thêm sản phẩm ở tab Sản phẩm trước.</p>}
        {lines.map((l, n) => (
          <div key={l.key} className="flex flex-wrap items-center gap-2" data-testid="order-line">
            <span className="w-6 text-sm text-slate-500">{n + 1}.</span>
            <Select
              aria-label={`Sản phẩm dòng ${n + 1}`}
              className="min-w-0 flex-1"
              value={l.product_id}
              onChange={(e) => update(l.key, { product_id: e.target.value, price: String(byId(e.target.value)?.price_vnd ?? "") })}
            >
              {products.map((p) => (
                <option key={p.product_id} value={p.product_id}>
                  {p.name}
                </option>
              ))}
            </Select>
            <Input
              aria-label={`Giá dòng ${n + 1}`}
              inputMode="numeric"
              className="w-32"
              value={l.price}
              onChange={(e) => update(l.key, { price: digits(e.target.value) })}
            />
            <Button type="button" variant="outline" size="sm" onClick={() => setLines(lines.filter((x) => x.key !== l.key))} aria-label={`Xoá dòng ${n + 1}`}>
              Xoá
            </Button>
            {!validPrice(prices[n]!) && <p className="w-full text-xs text-red-600">Giá từ 1 ₫ tới 1.000.000.000 ₫.</p>}
          </div>
        ))}
        <Button type="button" variant="outline" className="self-start" onClick={addLine} disabled={lines.length >= MAX_LINES || products.length === 0}>
          Thêm món
        </Button>
        {lines.length >= MAX_LINES && <p className="text-xs text-slate-500">Tối đa 10 món mỗi đơn.</p>}
      </fieldset>
      <p className="text-sm">
        Giá đơn: <strong data-testid="order-total">{formatVnd(total)}</strong> <span className="text-slate-500">(tổng các món)</span>
      </p>
      {error != null && !isApiError(error, "order_code_taken") && <Alert tone="error">{errorMessageVi(error)}</Alert>}
      <Button type="submit" disabled={pending || !allValid || !normalized}>
        Tạo đơn
      </Button>
    </form>
  );
}
