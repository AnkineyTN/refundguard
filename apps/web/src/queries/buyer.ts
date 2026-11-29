import type { BuyerRequestCreate, OrderLookupResult } from "@refundguard/contracts/types";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "@/api/http";

export const buyerKeys = {
  shop: (shopId: string) => ["buyer", "shop", shopId] as const,
  lookup: (shopId: string, code: string) => ["buyer", "lookup", shopId, code] as const,
  session: ["buyer", "session"] as const,
};

export function useShop(shopId: string) {
  return useQuery({ queryKey: buyerKeys.shop(shopId), queryFn: () => api("buyer.shop", { params: { shop_id: shopId } }), retry: false });
}

/** Lookup of an order already found on the previous screen; refetched after a reload. */
export function useOrderLookup(shopId: string, orderCode: string, initial?: OrderLookupResult) {
  return useQuery({
    queryKey: buyerKeys.lookup(shopId, orderCode),
    queryFn: () => api("buyer.orderLookup", { params: { shop_id: shopId }, body: { order_code: orderCode } }),
    initialData: initial,
    staleTime: 60_000,
    retry: false,
  });
}

export function useLookupMutation(shopId: string) {
  return useMutation({ mutationFn: (order_code: string) => api("buyer.orderLookup", { params: { shop_id: shopId }, body: { order_code } }) });
}

export function useCreateRequest(shopId: string) {
  return useMutation({ mutationFn: (body: BuyerRequestCreate) => api("buyer.createRequest", { params: { shop_id: shopId }, body }) });
}

export function useBuyerSession() {
  return useQuery({ queryKey: buyerKeys.session, queryFn: () => api("buyer.session", {}), retry: false });
}
