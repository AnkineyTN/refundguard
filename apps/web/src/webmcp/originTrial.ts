/**
 * Adds `<meta http-equiv="origin-trial">` for the WebMCP origin trial (docs/17 section 4). The token is public (not a
 * secret) but works only for the origin it was registered for. Empty token: nothing is added. Safe to call twice.
 * Call it before checking `"modelContext" in document`.
 */
export function injectOriginTrial(token: string | undefined, doc: Document = document): void {
  const value = token?.trim();
  if (!value) return;
  const already = Array.from(doc.head.querySelectorAll('meta[http-equiv="origin-trial"]')).some((m) => m.getAttribute("content") === value);
  if (already) return;
  const meta = doc.createElement("meta");
  meta.httpEquiv = "origin-trial";
  meta.content = value;
  doc.head.append(meta);
}
