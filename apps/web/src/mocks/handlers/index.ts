import type { RequestHandler } from "msw";
import type { MockableGroup } from "@/api/mode";
import { buyerHandlers } from "./buyer";
import { sellerHandlers } from "./seller";

/** Handlers per mocked group; filled in by B2 (buyer) and B3/B4 (seller). */
const byGroup: Record<MockableGroup, RequestHandler[]> = { buyer: buyerHandlers, seller: sellerHandlers };

export function handlersFor(groups: readonly MockableGroup[]): RequestHandler[] {
  return groups.flatMap((g) => byGroup[g]);
}
