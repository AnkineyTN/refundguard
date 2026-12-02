import type { DecisionEmailView, ItemId } from "@refundguard/contracts/types";

/**
 * (E1) The newest decision email that holds this line (RequestDetail.emails is newest last; absent or null on an
 * older server means none). The verdict page shows its state under the line's decision.
 */
export function latestEmailFor(emails: readonly DecisionEmailView[] | null | undefined, itemId: ItemId): DecisionEmailView | null {
  const list = emails ?? [];
  for (let n = list.length - 1; n >= 0; n--) if (list[n]!.item_ids.includes(itemId)) return list[n]!;
  return null;
}
