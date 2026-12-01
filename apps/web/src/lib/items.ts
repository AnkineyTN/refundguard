const VND = new Intl.NumberFormat("vi-VN");

/** 1250000 → "1.250.000 ₫". */
export function formatVnd(amount: number): string {
  return `${VND.format(amount)} ₫`;
}

/** price_vnd of the contract: an integer from 1 to 1,000,000,000. */
export const validPrice = (n: number): boolean => Number.isInteger(n) && n >= 1 && n <= 1_000_000_000;

/** quantity of an order line: an integer from 1 to 99 (docs/11-ui-changes.md §1). */
export const QUANTITY_MIN = 1;
export const QUANTITY_MAX = 99;

/** Nearest valid quantity: below 1 → 1, above 99 → 99, not a number → 1. */
export function clampQuantity(n: number): number {
  if (!Number.isFinite(n)) return QUANTITY_MIN;
  return Math.min(QUANTITY_MAX, Math.max(QUANTITY_MIN, Math.trunc(n)));
}

/** "Bánh x3": the product name and its quantity, the way every screen names an order line (docs/11-ui-changes.md §3.2). */
export function lineLabel(line: { product_name: string; quantity: number }): string {
  return `${line.product_name} x${line.quantity}`;
}
