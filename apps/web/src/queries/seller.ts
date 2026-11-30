import type { DecisionRequest, OrderCreateRequest, RequestLabel, RequestStatus, SellerLoginRequest, SellerRegisterRequest } from "@refundguard/contracts/types";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/http";
import { putFrame } from "@/api/upload";

export const sellerKeys = {
  me: ["seller", "me"] as const,
  link: ["seller", "link"] as const,
  products: ["seller", "products"] as const,
  orders: ["seller", "orders"] as const,
  requests: (label?: RequestLabel, status?: RequestStatus) => ["seller", "requests", label ?? "", status ?? ""] as const,
  request: (id: string) => ["seller", "request", id] as const,
};

export function useSellerMe() {
  return useQuery({ queryKey: sellerKeys.me, queryFn: () => api("seller.me", {}), retry: false });
}

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: SellerLoginRequest) => api("seller.login", { body }),
    onSuccess: (p) => qc.setQueryData(sellerKeys.me, p),
  });
}

export function useRegister() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: SellerRegisterRequest) => api("seller.register", { body }),
    onSuccess: (p) => qc.setQueryData(sellerKeys.me, p),
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: () => api("seller.logout", {}), onSettled: () => qc.removeQueries({ queryKey: ["seller"] }) });
}

export function useShopLink() {
  return useQuery({ queryKey: sellerKeys.link, queryFn: () => api("seller.shopLink", {}) });
}

export function useProducts() {
  return useQuery({ queryKey: sellerKeys.products, queryFn: () => api("seller.products", {}) });
}

/** Presign → PUT each JPEG → create the product (endpoints 6, 7). */
export function useCreateProduct() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ name, price_vnd, files }: { name: string; price_vnd: number; files: Blob[] }) => {
      const ids: string[] = [];
      for (const f of files) {
        const up = await api("seller.productImageUpload", {});
        await putFrame(up.upload_url, f, up.content_type);
        ids.push(up.image_id);
      }
      return api("seller.createProduct", { body: { name, price_vnd, image_ids: ids } });
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: sellerKeys.products }),
  });
}

export function useOrders() {
  return useQuery({ queryKey: sellerKeys.orders, queryFn: () => api("seller.orders", {}) });
}

export function useOrderCodeSuggestion() {
  return useQuery({ queryKey: ["seller", "order-code"], queryFn: () => api("seller.orderCodeSuggestion", {}), staleTime: Infinity });
}

export function useCreateOrder() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: OrderCreateRequest) => api("seller.createOrder", { body }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: sellerKeys.orders });
      qc.removeQueries({ queryKey: ["seller", "order-code"] });
    },
  });
}

export function useCreateTrialOrder() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: () => api("seller.createTrialOrder", {}), onSuccess: () => qc.invalidateQueries({ queryKey: sellerKeys.orders }) });
}

export function useRequests(label?: RequestLabel, status?: RequestStatus) {
  return useQuery({ queryKey: sellerKeys.requests(label, status), queryFn: () => api("seller.requests", { query: { label, status } }), refetchInterval: 5000 });
}

export function useRequestDetail(id: string) {
  return useQuery({
    queryKey: sellerKeys.request(id),
    queryFn: () => api("seller.request", { params: { request_id: id } }),
    refetchInterval: (q) => (q.state.data?.status === "assessing" || q.state.data?.status === "awaiting_extra" ? 2000 : false),
  });
}

function useDetailMutation<V>(fn: (v: V) => ReturnType<typeof api<"seller.request">>, id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (d) => {
      qc.setQueryData(sellerKeys.request(id), d);
      void qc.invalidateQueries({ queryKey: ["seller", "requests"] });
      void qc.invalidateQueries({ queryKey: sellerKeys.orders });
    },
  });
}

export function useDecide(id: string) {
  return useDetailMutation((body: DecisionRequest) => api("seller.decide", { params: { request_id: id }, body }), id);
}
export function useReopen(id: string) {
  return useDetailMutation(() => api("seller.reopen", { params: { request_id: id } }), id);
}
export function useDeleteFrames(id: string) {
  return useDetailMutation(() => api("seller.deleteFrames", { params: { request_id: id } }), id);
}
