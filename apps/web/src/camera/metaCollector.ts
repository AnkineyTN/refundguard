import type { CaptureMeta, FacingMode } from "@refundguard/contracts/types";
import { isMobileUa } from "./support";

interface Env {
  doc: Pick<Document, "visibilityState" | "addEventListener" | "removeEventListener">;
  now: () => Date;
  ua: string;
  uaMobile?: boolean;
}

function defaultEnv(): Env {
  const uaData = (navigator as Navigator & { userAgentData?: { mobile?: boolean } }).userAgentData;
  return { doc: document, now: () => new Date(), ua: navigator.userAgent, uaMobile: uaData?.mobile };
}

function mapFacing(v: string | undefined): FacingMode {
  return v === "environment" || v === "user" ? v : "unknown";
}

const VIRTUAL_CAMERA = /obs|virtual|snap camera|manycam|xsplit|vcam|droidcam|epoccam|camtwist/i;

/** B5: labels of common virtual camera drivers. The server decides; the UI only uses this for a warning. */
export function isVirtualCameraLabel(label: string): boolean {
  return VIRTUAL_CAMERA.test(label);
}

export interface MetaCollector {
  setTrack(track: MediaStreamTrack | null): void;
  /** Call when a beat attempt appears on screen; resets the per-attempt counters. */
  markBeatShown(): void;
  /** The stream stopped and was reopened during this attempt. */
  onRestart(): void;
  /** CaptureMeta for one attempt; `frameTimes` are the 3 capture times. */
  snapshot(frameTimes: string[]): CaptureMeta;
  dispose(): void;
}

/** Builds CaptureMeta (contracts/capture-meta.schema.json) for each beat attempt. */
export function createMetaCollector(env: Env = defaultEnv()): MetaCollector {
  let track: MediaStreamTrack | null = null;
  let hidden = 0;
  let restarted = false;
  let shownAt = env.now().toISOString();
  const onVis = () => {
    if (env.doc.visibilityState === "hidden") hidden += 1;
  };
  env.doc.addEventListener("visibilitychange", onVis);

  return {
    setTrack(t) {
      track = t;
    },
    markBeatShown() {
      shownAt = env.now().toISOString();
      hidden = 0;
      restarted = false;
    },
    onRestart() {
      restarted = true;
    },
    snapshot(frameTimes) {
      const settings = track?.getSettings?.() ?? {};
      return {
        beat_shown_at_client: shownAt,
        frame_captured_at_client: frameTimes,
        camera_label: (track?.label ?? "").slice(0, 200),
        facing_mode: mapFacing(settings.facingMode),
        track_width: settings.width ?? 0,
        track_height: settings.height ?? 0,
        device_is_mobile: env.uaMobile ?? isMobileUa(env.ua),
        hidden_count: hidden,
        camera_restarted: restarted,
        user_agent: env.ua.slice(0, 500),
      };
    },
    dispose() {
      env.doc.removeEventListener("visibilitychange", onVis);
    },
  };
}
