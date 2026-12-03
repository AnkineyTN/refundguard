/**
 * Client-side quick search of the seller tabs (task G1). Pure functions, no API: the lists are already loaded.
 * An empty query matches everything.
 */

/** Order code query: every whitespace removed, lower case. "dh cfu" -> "dhcfu". */
export function normalizeOrderQuery(s: string): string {
  return s.replace(/\s+/g, "").toLowerCase();
}

/** Same as `normalizeOrderQuery`, and the hyphen too, so "dh cfu" finds DH-CFUPXU and "dh-cfu" still does. */
const codeKey = (s: string) => normalizeOrderQuery(s).replaceAll("-", "");

/** Does the order code contain the query (partial match, ignoring case, spaces and hyphens)? */
export function matchOrderCode(orderCode: string, query: string): boolean {
  return codeKey(orderCode).includes(codeKey(query));
}

/** Lower case, Vietnamese accents removed (đ and Đ become d), runs of whitespace merged into one space, trimmed. */
export function foldVi(s: string): string {
  return s
    .toLowerCase()
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .replaceAll("đ", "d")
    .replace(/\s+/g, " ")
    .trim();
}

/** Does the product name contain the query (partial match, ignoring case and accents)? */
export function matchProductName(name: string, query: string): boolean {
  return foldVi(name).includes(foldVi(query));
}
