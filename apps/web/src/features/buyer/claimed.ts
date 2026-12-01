import { lineLabel } from "@/lib/items";

/** A line the buyer just sent a request for: the product and how many were bought. */
export interface ClaimedLine {
  product_name: string;
  quantity: number;
}

/**
 * Router state handed from the request form to /capture and /done: the lines the buyer just sent.
 * No personal data, never in the URL. Lost when the tab is reopened, so every reader treats it as optional.
 */
export interface ClaimedState {
  claimed: ClaimedLine[];
  /** True once the buyer has been through the capture screen (so the lines were photographed, not only sent). */
  captured?: boolean;
}

const isLine = (x: unknown): x is ClaimedLine => {
  const l = x as Partial<ClaimedLine> | null;
  return typeof l?.product_name === "string" && typeof l.quantity === "number" && Number.isInteger(l.quantity) && l.quantity >= 1;
};

export function claimedFrom(state: unknown): ClaimedLine[] {
  const c = (state as Partial<ClaimedState> | null)?.claimed;
  return Array.isArray(c) ? c.filter(isLine) : [];
}

export function capturedFrom(state: unknown): boolean {
  return (state as Partial<ClaimedState> | null)?.captured === true;
}

/** "Bánh x3, Cốc x1" for the lines just sent. */
export const claimedLabels = (claimed: readonly ClaimedLine[]): string[] => claimed.map(lineLabel);

/** (P1) "Bình gốm x3, Cốc": the lines waiting for an extra beat, " x{quantity}" only above 1 (docs/12-ui-extra-beat.md §2.1). */
export const extraItemsText = (items: readonly { item_label: string; quantity: number }[]): string =>
  items.map((i) => (i.quantity > 1 ? `${i.item_label} x${i.quantity}` : i.item_label)).join(", ");
