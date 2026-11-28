import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap, type S } from "@/api/client";
import { devValidate } from "@/api/devValidate";
import { qk } from "./keys";

function useInvalidateSeller() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: ["seller"] });
}

export const useSellerMe = () =>
  useQuery({ queryKey: qk.sellerMe, queryFn: () => unwrap(api.GET("/api/seller/me")), retry: false, staleTime: 60_000 });

export function useSellerLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S<"SellerLoginBody">) => unwrap(api.POST("/api/seller/auth/login", { body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["seller"] }),
  });
}

export function useDemoLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/seller/auth/demo-login")),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["seller"] }),
  });
}

export function useSellerLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/seller/auth/logout")),
    onSettled: () => qc.removeQueries({ queryKey: ["seller"] }),
  });
}

export const useSellerStats = () => useQuery({ queryKey: qk.sellerStats, queryFn: () => unwrap(api.GET("/api/seller/stats")) });

export const useSellerRequests = (status?: S<"RequestStatus">) =>
  useInfiniteQuery({
    queryKey: qk.sellerRequests(status),
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      unwrap(api.GET("/api/seller/requests", { params: { query: { ...(status ? { status } : {}), ...(pageParam ? { cursor: pageParam } : {}) } } })),
    getNextPageParam: (last) => last.nextCursor ?? undefined,
  });

/** G15: URLs are re-signed on every GET → 5 min staleTime, refetch on focus (default) and on <img> error. */
export const useSellerRequest = (requestId: string) =>
  useQuery({
    queryKey: qk.sellerRequest(requestId),
    queryFn: async () => {
      const d = await unwrap(api.GET("/api/seller/requests/{requestId}", { params: { path: { requestId } } }));
      devValidate("verdict", d.verdict, "sellerRequest");
      return d;
    },
    staleTime: 5 * 60_000,
    refetchInterval: (q) => (q.state.data?.status === "analyzing" ? 3000 : false),
  });

export function useDecision(requestId: string) {
  const invalidate = useInvalidateSeller();
  return useMutation({
    mutationFn: (body: S<"DecisionBody">) =>
      unwrap(api.POST("/api/seller/requests/{requestId}/decision", { params: { path: { requestId } }, body })),
    onSettled: invalidate,
  });
}

export function useRetryAnalysis(requestId: string) {
  const invalidate = useInvalidateSeller();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/seller/requests/{requestId}/retry-analysis", { params: { path: { requestId } } })),
    onSettled: invalidate,
  });
}

export const useBatchAlerts = (status?: S<"BatchAlertStatus">) =>
  useQuery({
    queryKey: qk.batchAlerts(status),
    queryFn: () => unwrap(api.GET("/api/seller/batch-alerts", { params: { query: status ? { status } : {} } })),
  });

export function usePatchBatchAlert() {
  const invalidate = useInvalidateSeller();
  return useMutation({
    mutationFn: ({ alertId, status }: { alertId: string; status: S<"PatchBatchAlertBody">["status"] }) =>
      unwrap(api.PATCH("/api/seller/batch-alerts/{alertId}", { params: { path: { alertId } }, body: { status } })),
    onSettled: invalidate,
  });
}

export const useSellerProducts = () =>
  useQuery({ queryKey: qk.sellerProducts, queryFn: () => unwrap(api.GET("/api/seller/products")) });

export function useCreateProduct() {
  const invalidate = useInvalidateSeller();
  return useMutation({
    mutationFn: (body: S<"CreateProductBody">) => unwrap(api.POST("/api/seller/products", { body })),
    onSettled: invalidate,
  });
}

export function usePatchProduct() {
  const invalidate = useInvalidateSeller();
  return useMutation({
    mutationFn: ({ productId, body }: { productId: string; body: S<"PatchProductBody"> }) =>
      unwrap(api.PATCH("/api/seller/products/{productId}", { params: { path: { productId } }, body })),
    onSettled: invalidate,
  });
}

export function useUploadReference() {
  const invalidate = useInvalidateSeller();
  return useMutation({
    mutationFn: ({ productId, file }: { productId: string; file: File }) => {
      const form = new FormData();
      form.append("image", file);
      return unwrap(
        api.POST("/api/seller/products/{productId}/images", {
          params: { path: { productId } },
          body: { image: "" },
          bodySerializer: () => form,
        }),
      );
    },
    onSettled: invalidate,
  });
}

export function useDeleteReference() {
  const invalidate = useInvalidateSeller();
  return useMutation({
    mutationFn: ({ productId, imageId }: { productId: string; imageId: string }) =>
      unwrap(api.DELETE("/api/seller/products/{productId}/images/{imageId}", { params: { path: { productId, imageId } } })),
    onSettled: invalidate,
  });
}
