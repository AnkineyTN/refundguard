/** docs/contracts/api.md §1: strip spaces/dots/dashes, turn +84/84 into 0; valid only as 10 digits starting with 0. */
export function normalizePhone(raw: string): string | null {
  let s = raw.replace(/[\s.\-()]/g, "");
  if (s.startsWith("+84")) s = `0${s.slice(3)}`;
  else if (s.startsWith("84") && s.length === 11) s = `0${s.slice(2)}`;
  return /^0\d{9}$/.test(s) ? s : null;
}
