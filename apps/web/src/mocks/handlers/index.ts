import type { ApiGroup } from "@/api/mode";
import { buyerHandlers } from "./buyer";
import { publicHandlers } from "./public";
import { sellerHandlers } from "./seller";

const byGroup = { public: publicHandlers, buyer: buyerHandlers, seller: sellerHandlers } as const;

/** Handlers for the mocked groups only; real groups bypass MSW entirely. */
export function handlersFor(groups: readonly ApiGroup[]) {
  return groups.flatMap((g) => byGroup[g]);
}
