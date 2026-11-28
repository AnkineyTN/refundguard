import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { CaptureMeta } from "@refundguard/contracts/types";
import { api, unwrap, type S } from "@/api/client";
import { devValidate } from "@/api/devValidate";
import { ApiError } from "@/api/errors";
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

export const nextStepCall = (challengeId: string) =>
  unwrap(api.POST("/api/buyer/challenges/{challengeId}/next-step", { params: { path: { challengeId } } }));

/** multipart: `image` JPEG + `meta` CaptureMeta JSON (snake_case, unchanged). 422 late → resolves with the late result. */
export async function uploadFrameCall(stepId: string, image: Blob, meta: CaptureMeta): Promise<S<"FrameResult">> {
  devValidate("capture_meta", meta, "uploadFrame");
  const form = new FormData();
  form.append("image", image, "frame.jpg");
  form.append("meta", JSON.stringify(meta));
  try {
    return await unwrap(
      api.POST("/api/buyer/steps/{stepId}/frames", {
        params: { path: { stepId } },
        body: { image: "", meta: "" }, // replaced by bodySerializer
        bodySerializer: () => form,
      }),
    );
  } catch (e) {
    if (e instanceof ApiError && e.code === "STEP_DEADLINE_EXCEEDED") return e.details as unknown as S<"FrameResult">;
    throw e;
  }
}
