export interface OrderDiscountMeta {
  orderDiscountPct: number;
  /** Keyed by product_id. */
  items: Record<
    string,
    {
      basePriceVnd: number;
      lineDiscountPct: number;
    }
  >;
}

const STORAGE_KEY = "tk-order-discounts-v1";

function readAll(): Record<string, OrderDiscountMeta> {
  if (typeof window === "undefined") return {};
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as unknown;
    return parsed && typeof parsed === "object" ? (parsed as Record<string, OrderDiscountMeta>) : {};
  } catch {
    return {};
  }
}

function writeAll(data: Record<string, OrderDiscountMeta>): void {
  if (typeof window === "undefined") return;
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(data));
  } catch {
    // Ignore storage quota / restricted context errors.
  }
}

export function getOrderDiscountMeta(orderCode: string): OrderDiscountMeta | null {
  const all = readAll();
  return all[orderCode.toUpperCase()] ?? null;
}

export function saveOrderDiscountMeta(orderCode: string, meta: OrderDiscountMeta): void {
  const all = readAll();
  const hasAnyDiscount = meta.orderDiscountPct > 0 || Object.values(meta.items).some((i) => i.lineDiscountPct > 0);
  if (!hasAnyDiscount) {
    delete all[orderCode.toUpperCase()];
  } else {
    all[orderCode.toUpperCase()] = meta;
  }
  writeAll(all);
}

export function deleteOrderDiscountMeta(orderCode: string): void {
  const all = readAll();
  if (orderCode.toUpperCase() in all) {
    delete all[orderCode.toUpperCase()];
    writeAll(all);
  }
}
