import type {
  DecisionRequest,
  OrderCode,
  OrderCreateRequest,
  OrderUpdateRequest,
  RequestDetail,
  RequestLabel,
  RequestStatus,
  SellerLoginRequest,
  SellerRegisterRequest,
} from "@refundguard/contracts/types";
import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { api } from "@/api/http";
import { putFrame } from "@/api/upload";

export const sellerKeys = {
  me: ["seller", "me"] as const,
  link: ["seller", "link"] as const,
  products: ["seller", "products"] as const,
  orders: ["seller", "orders"] as const,
  requests: (label?: RequestLabel, status?: RequestStatus) => ["seller", "requests", label ?? "", status ?? ""] as const,
  orderRequests: (orderCode: OrderCode) => ["seller", "requests", "order", orderCode] as const,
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

/** Presign → PUT each JPEG (endpoint 6); returns the image ids in order. */
async function uploadImages(files: Blob[]): Promise<string[]> {
  const ids: string[] = [];
  for (const f of files) {
    const up = await api("seller.productImageUpload", {});
    await putFrame(up.upload_url, f, up.content_type);
    ids.push(up.image_id);
  }
  return ids;
}

/** Presign → PUT each JPEG → create the product (endpoints 6, 7). */
export function useCreateProduct() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ name, price_vnd, files }: { name: string; price_vnd: number; files: Blob[] }) =>
      api("seller.createProduct", { body: { name, price_vnd, image_ids: await uploadImages(files) } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: sellerKeys.products }),
  });
}

/**
 * Endpoint 28: changes only the fields given. `image_ids` (images to keep) and `files` (new photos, uploaded first)
 * together replace the whole image list; pass neither to leave the images alone. 409 product_in_use when the product
 * is in an order.
 */
export function useUpdateProduct() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ product_id, name, price_vnd, image_ids, files }: { product_id: string; name?: string; price_vnd?: number; image_ids?: string[]; files?: Blob[] }) => {
      const added = files?.length ? await uploadImages(files) : [];
      const replace = image_ids !== undefined || added.length > 0;
      return api("seller.updateProduct", { params: { product_id }, body: { name, price_vnd, image_ids: replace ? [...(image_ids ?? []), ...added] : undefined } });
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: sellerKeys.products }),
    // product_in_use means the list was stale: refetch so in_use is right.
    onError: () => qc.invalidateQueries({ queryKey: sellerKeys.products }),
  });
}

/** Endpoint 29 (204). 409 product_in_use when the product is in an order. */
export function useDeleteProduct() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (product_id: string) => api("seller.deleteProduct", { params: { product_id } }),
    onSettled: () => qc.invalidateQueries({ queryKey: sellerKeys.products }),
  });
}

/** Endpoint 12. `pollMs` refreshes the list on a timer (the requests tab, where buyers add requests while it is open). */
export function useOrders(pollMs?: number) {
  return useQuery({ queryKey: sellerKeys.orders, queryFn: () => api("seller.orders", {}), refetchInterval: pollMs });
}

export function useOrderCodeSuggestion() {
  return useQuery({ queryKey: ["seller", "order-code"], queryFn: () => api("seller.orderCodeSuggestion", {}), staleTime: Infinity });
}

/** After an order is created (by the form or by a WebMCP tool): lists are stale, and the suggested code is used up. */
export function afterOrderCreated(qc: QueryClient, opts: { dropCodeSuggestion: boolean }) {
  void qc.invalidateQueries({ queryKey: sellerKeys.orders });
  void qc.invalidateQueries({ queryKey: sellerKeys.products }); // Product.in_use may flip
  if (opts.dropCodeSuggestion) qc.removeQueries({ queryKey: ["seller", "order-code"] });
}

export function useCreateOrder() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: OrderCreateRequest) => api("seller.createOrder", { body }),
    onSuccess: () => afterOrderCreated(qc, { dropCodeSuggestion: true }),
  });
}

export function useCreateTrialOrder() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api("seller.createTrialOrder", {}),
    onSuccess: () => afterOrderCreated(qc, { dropCodeSuggestion: false }),
  });
}

/** Endpoint 30: replaces every line; the order code does not change. 409 order_has_requests once the order had a request. */
export function useUpdateOrder() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ order_code, body }: { order_code: OrderCode; body: OrderUpdateRequest }) => api("seller.updateOrder", { params: { order_code }, body }),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: sellerKeys.orders });
      void qc.invalidateQueries({ queryKey: sellerKeys.products });
    },
  });
}

/** Endpoint 31 (204). 409 order_has_requests once the order had a request. */
export function useDeleteOrder() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (order_code: OrderCode) => api("seller.deleteOrder", { params: { order_code } }),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: sellerKeys.orders });
      void qc.invalidateQueries({ queryKey: sellerKeys.products });
    },
  });
}

export function useRequests(label?: RequestLabel, status?: RequestStatus) {
  return useQuery({ queryKey: sellerKeys.requests(label, status), queryFn: () => api("seller.requests", { query: { label, status } }), refetchInterval: 5000 });
}

/** Endpoint 13 with `order_code=`: every request of one order, newest first. Off until `orderCode` is set (the order is expanded). */
export function useOrderRequests(orderCode: OrderCode | undefined) {
  return useQuery({
    queryKey: sellerKeys.orderRequests(orderCode ?? ""),
    queryFn: () => api("seller.requests", { query: { order_code: orderCode } }),
    enabled: orderCode !== undefined,
    refetchInterval: 5000,
  });
}

/**
 * Endpoint 14 is read again every 2 s while the assessment runs, every 4 s while the buyer is still capturing (so a page opened
 * early shows the verdict and the decision buttons as soon as they exist), and every 5 s while awaiting_extra (P1: it only waits
 * for the buyer or the deadline). Every other status is final for this page.
 */
export function detailRefetchMs(status: RequestStatus | undefined): number | false {
  return status === "assessing" ? 2000 : status === "capturing" ? 4000 : status === "awaiting_extra" ? 5000 : false;
}

export function useRequestDetail(id: string) {
  return useQuery({
    queryKey: sellerKeys.request(id),
    queryFn: () => api("seller.request", { params: { request_id: id } }),
    refetchInterval: (q) => detailRefetchMs(q.state.data?.status),
  });
}

/** After a decision, reopen or frame deletion (by the page or by a WebMCP tool): the answer is the new detail. */
export function afterRequestChanged(qc: QueryClient, id: string, d: RequestDetail) {
  qc.setQueryData(sellerKeys.request(id), d);
  void qc.invalidateQueries({ queryKey: ["seller", "requests"] });
  void qc.invalidateQueries({ queryKey: sellerKeys.orders });
}

function useDetailMutation<V>(fn: (v: V) => ReturnType<typeof api<"seller.request">>, id: string) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: (d) => afterRequestChanged(qc, id, d) });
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
