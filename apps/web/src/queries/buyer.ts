import type { BuyerRequestCreate, BuyerSession } from "@refundguard/contracts/types";
import { useMutation, useQuery, type QueryClient } from "@tanstack/react-query";
import { api } from "@/api/http";

export const buyerKeys = {
  shop: (shopId: string) => ["buyer", "shop", shopId] as const,
  session: ["buyer", "session"] as const,
};

/**
 * The tk_buyer cookie just changed hands (a request sent again after a reopen (20), a session moved by a handoff (23)):
 * whatever the cache holds under the session key belongs to the old session, as data or as a 410. Drop it before the
 * capture page mounts, so that it asks (21) for the new session and never builds on the old one.
 */
export function forgetBuyerSession(qc: QueryClient): void {
  void qc.cancelQueries({ queryKey: buyerKeys.session });
  qc.removeQueries({ queryKey: buyerKeys.session });
}

export function useShop(shopId: string) {
  return useQuery({ queryKey: buyerKeys.shop(shopId), queryFn: () => api("buyer.shop", { params: { shop_id: shopId } }), retry: false });
}

export function useLookupMutation(shopId: string) {
  return useMutation({ mutationFn: (order_code: string) => api("buyer.orderLookup", { params: { shop_id: shopId }, body: { order_code } }) });
}

export function useCreateRequest(shopId: string) {
  return useMutation({ mutationFn: (body: BuyerRequestCreate) => api("buyer.createRequest", { params: { shop_id: shopId }, body }) });
}

/** (P1) The session is still moving on its own: the first assessment runs, or an extra beat waits. */
export const sessionWaits = (s: BuyerSession | undefined): boolean => s?.status === "assessing" || s?.status === "extra_pending";

/** Past capture_expires_at by the server's own clock (server_now), when the server sent it. */
const pastCaptureWindow = (s: BuyerSession): boolean => s.server_now !== undefined && Date.parse(s.server_now) >= Date.parse(s.capture_expires_at);

/**
 * Endpoint 21. With `pollMs`, it is called again while the session waits (assessing or extra_pending), and stops on
 * complete or expired, on any error (410 included), or past capture_expires_at (docs/12-ui-extra-beat.md §2.1, §2.3).
 */
export function useBuyerSession({ pollMs, enabled = true }: { pollMs?: number; enabled?: boolean } = {}) {
  return useQuery({
    queryKey: buyerKeys.session,
    queryFn: () => api("buyer.session", {}),
    retry: false,
    enabled,
    refetchInterval: (q) => {
      const d = q.state.data;
      if (!pollMs || q.state.status === "error") return false;
      if (!d) return pollMs;
      return sessionWaits(d) && !pastCaptureWindow(d) ? pollMs : false;
    },
  });
}
