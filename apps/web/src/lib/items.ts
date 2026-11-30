/** Position of each order line among the lines of the same product: k of m (1-based). */
export function unitPositions(items: readonly { product_id: string }[]): { k: number; m: number }[] {
  const total = new Map<string, number>();
  for (const i of items) total.set(i.product_id, (total.get(i.product_id) ?? 0) + 1);
  const seen = new Map<string, number>();
  return items.map((i) => {
    const k = (seen.get(i.product_id) ?? 0) + 1;
    seen.set(i.product_id, k);
    return { k, m: total.get(i.product_id)! };
  });
}

/**
 * item_label of docs/contracts/api.md §6 step 4: the product name, plus " (món k/m)" when the order has m lines
 * of that product.
 */
export function itemLabels(items: readonly { product_id: string; product_name: string }[]): string[] {
  const pos = unitPositions(items);
  return items.map((i, n) => (pos[n]!.m > 1 ? `${i.product_name} (món ${pos[n]!.k}/${pos[n]!.m})` : i.product_name));
}

/** The buyer's picker shows duplicates as "Cốc gốm men lam (1/2)" (docs/10-web-guide.md §5.2). */
export function shortItemLabels(items: readonly { product_id: string; product_name: string }[]): string[] {
  const pos = unitPositions(items);
  return items.map((i, n) => (pos[n]!.m > 1 ? `${i.product_name} (${pos[n]!.k}/${pos[n]!.m})` : i.product_name));
}

const VND = new Intl.NumberFormat("vi-VN");

/** 1250000 → "1.250.000 ₫". */
export function formatVnd(amount: number): string {
  return `${VND.format(amount)} ₫`;
}

/** price_vnd of the contract: an integer from 1 to 1,000,000,000. */
export const validPrice = (n: number): boolean => Number.isInteger(n) && n >= 1 && n <= 1_000_000_000;
