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

export interface MetaCollector {
  setTrack(track: MediaStreamTrack | null): void;
  /** Call when a step (or its attempt-2 variant) appears on screen; resets per-step counters. */
  markStepShown(): void;
  /** The stream stopped and was reopened during this step. */
  onRestart(): void;
  snapshot(): CaptureMeta;
  dispose(): void;
}

/** Builds CaptureMeta (contracts/capture-meta.schema.json, snake_case) for each frame. */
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
    markStepShown() {
      shownAt = env.now().toISOString();
      hidden = 0;
      restarted = false;
    },
    onRestart() {
      restarted = true;
    },
    snapshot() {
      const settings = track?.getSettings?.() ?? {};
      const meta: CaptureMeta = {
        captured_at_client: env.now().toISOString(),
        step_shown_at_client: shownAt,
        hidden_count: hidden,
        camera_label: track?.label ?? "",
        facing_mode: mapFacing(settings.facingMode),
        device_is_mobile: env.uaMobile ?? isMobileUa(env.ua),
        camera_restarted: restarted,
        user_agent: env.ua,
      };
      if (settings.width) meta.track_width = settings.width;
      if (settings.height) meta.track_height = settings.height;
      return meta;
    },
    dispose() {
      env.doc.removeEventListener("visibilitychange", onVis);
    },
  };
}
