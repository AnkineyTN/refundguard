import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap, type S } from "@/api/client";
import { saveTrackingUrl } from "@/lib/trackingLinks";
import { qk } from "./keys";

export const useCreateRequest = () =>
  useMutation({
    mutationFn: (body: S<"CreateRequestBody">) => unwrap(api.POST("/api/buyer/requests", { body })),
    onSuccess: (res) => saveTrackingUrl(res.requestCode, res.trackingUrl),
  });

export const useTrackExchange = () =>
  useMutation({ mutationFn: (body: S<"TrackExchangeBody">) => unwrap(api.POST("/api/buyer/track/exchange", { body })) });

export const useBuyerRequest = (requestCode: string, opts: { enabled?: boolean } = {}) =>
  useQuery({
    queryKey: qk.buyerRequest(requestCode),
    queryFn: () => unwrap(api.GET("/api/buyer/requests/{requestCode}", { params: { path: { requestCode } } })),
    enabled: opts.enabled ?? true,
    refetchInterval: (q) => (q.state.data?.buyerStatus === "under_review" ? 3000 : false),
  });

export const useRotateTrackingLink = (requestCode: string) =>
  useMutation({
    mutationFn: () =>
      unwrap(api.POST("/api/buyer/requests/{requestCode}/tracking-link", { params: { path: { requestCode } } })),
    onSuccess: (res) => saveTrackingUrl(requestCode, res.trackingUrl),
  });

export function useStartChallenge(requestCode: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      unwrap(api.POST("/api/buyer/requests/{requestCode}/challenges", { params: { path: { requestCode } } })),
    onSettled: () => qc.invalidateQueries({ queryKey: qk.buyerRequest(requestCode) }),
  });
}
