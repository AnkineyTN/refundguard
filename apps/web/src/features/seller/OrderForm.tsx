import type { OrderCreateRequest, Product } from "@refundguard/contracts/types";
import { useState } from "react";
import { errorMessageVi, isApiError } from "@/api/errors";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/form";

const MAX_ITEMS = 10;

/** New order: a code (pre-filled with the server's suggestion), 1–10 products, optional value in VND. */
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
  const [picked, setPicked] = useState<string[]>([]);
  const [value, setValue] = useState("");
  const full = picked.length >= MAX_ITEMS;
  const toggle = (id: string) => setPicked((xs) => (xs.includes(id) ? xs.filter((x) => x !== id) : [...xs, id]));
  const normalized = code.replace(/\s+/g, "").toUpperCase();
  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (picked.length === 0) return;
        const v = value.replace(/\D/g, "");
        onSubmit({ order_code: normalized, product_ids: picked, order_value_vnd: v ? Number(v) : null });
      }}
    >
      <Label htmlFor="order-code">Mã đơn</Label>
      <Input id="order-code" value={code} onChange={(e) => setCode(e.target.value)} />
      {isApiError(error, "order_code_taken") && <p className="text-sm text-red-600">{error.messageVi}</p>}
      <fieldset className="flex flex-col gap-1">
        <legend className="mb-1 text-sm font-medium text-slate-700">Sản phẩm trong đơn ({picked.length}/{MAX_ITEMS})</legend>
        {products.map((p) => (
          <label key={p.product_id} className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="size-4"
              aria-label={p.name}
              checked={picked.includes(p.product_id)}
              disabled={full && !picked.includes(p.product_id)}
              onChange={() => toggle(p.product_id)}
            />
            {p.name}
          </label>
        ))}
        {full && <p className="text-xs text-slate-500">Tối đa 10 món mỗi đơn.</p>}
      </fieldset>
      <Label htmlFor="order-value">Giá trị đơn (VND, không bắt buộc)</Label>
      <Input id="order-value" inputMode="numeric" value={value} onChange={(e) => setValue(e.target.value)} />
      {error != null && !isApiError(error, "order_code_taken") && <Alert tone="error">{errorMessageVi(error)}</Alert>}
      <Button type="submit" disabled={pending || picked.length === 0 || !normalized}>
        Tạo đơn
      </Button>
    </form>
  );
}
