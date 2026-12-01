import type { BeatCompleteResult, BeatView } from "@refundguard/contracts/types";
import type { CameraSupport } from "./support";

export type Phase = "idle" | "starting" | "issuing" | "live" | "capturing" | "uploading" | "checking" | "result" | "unavailable" | "ended" | "done";
export type EndReason = "moved" | "expired" | "complete" | "other";

export interface CaptureState {
  phase: Phase;
  streamReady: boolean;
  beat: BeatView | null;
  result: BeatCompleteResult | null;
  error: string | null;
  unavailable: Exclude<CameraSupport, "ok"> | null;
  ended: EndReason | null;
}

export type CaptureEvent =
  | { type: "START" }
  | { type: "STREAM_READY" }
  | { type: "STREAM_FAILED"; reason: Exclude<CameraSupport, "ok"> | null; message?: string }
  | { type: "STREAM_ENDED" }
  | { type: "REQUEST_BEAT" }
  | { type: "BEAT_LOADED"; beat: BeatView }
  | { type: "CAPTURE" }
  | { type: "FRAMES_READY" }
  | { type: "UPLOADED" }
  | { type: "CHECKED"; result: BeatCompleteResult }
  | { type: "FAILED"; message: string }
  /** Past deadline + 5 s: the old beat is gone until beats/next answers. */
  | { type: "BEAT_EXPIRED"; message: string }
  | { type: "ENDED"; reason: EndReason; message?: string }
  | { type: "COMPLETED" }
  /** (P1) Back to idle with the camera off: the first beats are done and the extra beat phase may follow. */
  | { type: "RESET" };

export const initialCapture: CaptureState = {
  phase: "idle",
  streamReady: false,
  beat: null,
  result: null,
  error: null,
  unavailable: null,
  ended: null,
};

/** `live` needs both a running stream and an issued beat. */
function settle(s: CaptureState): CaptureState {
  if ((s.phase === "starting" || s.phase === "issuing") && s.streamReady && s.beat && !s.result) return { ...s, phase: "live" };
  return s;
}

/**
 * W-13/W-14 for 3 beats × 3 frames:
 * idle ─START→ starting ─(stream + beat)→ live ─CAPTURE→ capturing ─FRAMES_READY→ uploading ─UPLOADED→ checking
 * ─CHECKED→ result ─REQUEST_BEAT→ issuing ─BEAT_LOADED→ live (retry or next beat) │ ─COMPLETED→ done.
 */
export function captureReducer(s: CaptureState, e: CaptureEvent): CaptureState {
  switch (e.type) {
    case "START":
      return s.phase === "idle" ? settle({ ...s, phase: "starting", error: null }) : s;
    case "STREAM_READY":
      return settle({ ...s, streamReady: true });
    case "STREAM_FAILED":
      if (e.reason) return { ...s, phase: "unavailable", streamReady: false, unavailable: e.reason };
      return { ...s, phase: "idle", streamReady: false, error: e.message ?? "Không mở được camera. Thử lại." };
    case "STREAM_ENDED":
      if (s.phase === "live" || s.phase === "capturing") return { ...s, phase: "starting", streamReady: false };
      return { ...s, streamReady: false };
    case "REQUEST_BEAT":
      return s.phase === "result" ? { ...s, phase: "issuing", error: null } : s;
    case "BEAT_LOADED":
      return settle({ ...s, beat: e.beat, result: null, error: null, phase: s.phase === "live" ? "issuing" : s.phase });
    case "CAPTURE":
      return s.phase === "live" ? { ...s, phase: "capturing", error: null } : s;
    case "FRAMES_READY":
      return s.phase === "capturing" ? { ...s, phase: "uploading" } : s;
    case "UPLOADED":
      return s.phase === "uploading" ? { ...s, phase: "checking" } : s;
    case "CHECKED":
      return s.phase === "checking" ? { ...s, phase: "result", result: e.result } : s;
    case "FAILED":
      if (s.phase === "capturing" || s.phase === "uploading" || s.phase === "checking") {
        return { ...s, phase: s.streamReady ? "live" : "starting", error: e.message };
      }
      return { ...s, error: e.message };
    case "BEAT_EXPIRED":
      return { ...s, phase: "issuing", beat: null, result: null, error: e.message };
    case "ENDED":
      return { ...s, phase: "ended", ended: e.reason, error: e.message ?? null };
    case "COMPLETED":
      return { ...s, phase: "done" };
    case "RESET":
      return initialCapture;
  }
}
