import type { S } from "@/api/client";
import type { CameraSupport } from "./support";

export type Phase = "idle" | "starting" | "live" | "capturing" | "uploading" | "result" | "unavailable" | "done";

export interface CaptureState {
  phase: Phase;
  streamReady: boolean;
  step: S<"NextStepResponse"> | null;
  result: S<"FrameResult"> | null;
  error: string | null;
  unavailable: Exclude<CameraSupport, "ok"> | null;
}

export type CaptureEvent =
  | { type: "START" }
  | { type: "STREAM_READY" }
  | { type: "STREAM_FAILED"; reason: Exclude<CameraSupport, "ok"> | null; message?: string }
  | { type: "STREAM_ENDED" }
  | { type: "STEP_LOADED"; step: S<"NextStepResponse"> }
  | { type: "CAPTURE" }
  | { type: "CAPTURE_FAILED"; message: string }
  | { type: "ENCODED" }
  | { type: "UPLOAD_DONE"; result: S<"FrameResult"> }
  | { type: "UPLOAD_FAILED"; message: string }
  | { type: "COMPLETED" };

export const initialCapture: CaptureState = {
  phase: "idle",
  streamReady: false,
  step: null,
  result: null,
  error: null,
  unavailable: null,
};

/** `live` needs both a running stream and an issued step. */
function settle(s: CaptureState): CaptureState {
  if (s.phase === "starting" && s.streamReady && s.step && !s.result) return { ...s, phase: "live" };
  return s;
}

/**
 * W-13/W-14 state machine:
 * idle ─START→ starting ─(stream + step)→ live ─CAPTURE→ capturing ─ENCODED→ uploading ─UPLOAD_DONE→ result
 * result ─STEP_LOADED (after next-step)→ live; ─COMPLETED→ done; live ─STREAM_ENDED→ starting (restart).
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
    case "STEP_LOADED": {
      const next = { ...s, step: e.step, result: null, error: null };
      if (s.phase === "result" || s.phase === "live") return settle({ ...next, phase: "starting" });
      return settle(next);
    }
    case "CAPTURE":
      return s.phase === "live" ? { ...s, phase: "capturing", error: null } : s;
    case "CAPTURE_FAILED":
      return s.phase === "capturing" ? { ...s, phase: "live", error: e.message } : s;
    case "ENCODED":
      return s.phase === "capturing" ? { ...s, phase: "uploading" } : s;
    case "UPLOAD_DONE":
      return s.phase === "uploading" ? { ...s, phase: "result", result: e.result } : s;
    case "UPLOAD_FAILED":
      return s.phase === "uploading" ? settle({ ...s, phase: s.streamReady ? "live" : "starting", error: e.message }) : s;
    case "COMPLETED":
      return { ...s, phase: "done" };
  }
}
