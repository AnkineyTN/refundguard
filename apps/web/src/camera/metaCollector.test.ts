import { describe, expect, it } from "vitest";
import { contractErrors } from "@/lib/contracts";
import { createMetaCollector, isVirtualCameraLabel } from "./metaCollector";

function fakeDoc() {
  let state: DocumentVisibilityState = "visible";
  const listeners: (() => void)[] = [];
  return {
    get visibilityState() {
      return state;
    },
    addEventListener: (_: string, fn: () => void) => listeners.push(fn),
    removeEventListener: () => undefined,
    set(v: DocumentVisibilityState) {
      state = v;
      listeners.forEach((l) => l());
    },
  } as unknown as Document & { set(v: DocumentVisibilityState): void };
}
const track = (settings: MediaTrackSettings, label = "Back Camera") => ({ label, getSettings: () => settings }) as unknown as MediaStreamTrack;
const T = ["2026-11-29T08:00:01.000Z", "2026-11-29T08:00:01.400Z", "2026-11-29T08:00:01.800Z"];

describe("createMetaCollector", () => {
  it("hidden_count counts hidden transitions since markBeatShown", () => {
    const doc = fakeDoc();
    const c = createMetaCollector({ doc, now: () => new Date("2026-11-29T08:00:00.000Z"), ua: "iPhone" });
    doc.set("hidden");
    doc.set("visible");
    c.markBeatShown();
    doc.set("hidden");
    doc.set("visible");
    doc.set("hidden");
    expect(c.snapshot(T).hidden_count).toBe(2);
  });

  it("snapshot is a valid CaptureMeta with the 3 frame times", () => {
    const c = createMetaCollector({ doc: fakeDoc(), now: () => new Date("2026-11-29T08:00:00.000Z"), ua: "Mozilla/5.0 (iPhone)" });
    c.setTrack(track({ facingMode: "environment", width: 1920, height: 1080 }, ""));
    c.markBeatShown();
    const m = c.snapshot(T);
    expect(m).toMatchObject({
      beat_shown_at_client: "2026-11-29T08:00:00.000Z",
      frame_captured_at_client: T,
      camera_label: "",
      facing_mode: "environment",
      track_width: 1920,
      track_height: 1080,
      device_is_mobile: true,
    });
    expect(contractErrors("capture_meta", m)).toEqual([]);
  });

  it("unknown track size is 0 and facing maps to unknown; restart resets per beat", () => {
    const c = createMetaCollector({ doc: fakeDoc(), now: () => new Date(), ua: "Mozilla/5.0 (Macintosh)" });
    c.setTrack(track({ facingMode: "left" as never }));
    c.onRestart();
    expect(c.snapshot(T)).toMatchObject({ facing_mode: "unknown", camera_restarted: true, device_is_mobile: false, track_width: 0, track_height: 0 });
    c.markBeatShown();
    expect(c.snapshot(T).camera_restarted).toBe(false);
  });

  it("truncates long labels and user agents to the contract limits", () => {
    const c = createMetaCollector({ doc: fakeDoc(), now: () => new Date(), ua: "x".repeat(900) });
    c.setTrack(track({}, "y".repeat(300)));
    expect(contractErrors("capture_meta", c.snapshot(T))).toEqual([]);
  });
});

describe("isVirtualCameraLabel", () => {
  it.each(["OBS Virtual Camera", "Snap Camera", "ManyCam Virtual Webcam", "XSplit VCam", "e2eSoft VCam"])("%s is virtual", (l) =>
    expect(isVirtualCameraLabel(l)).toBe(true),
  );
  it.each(["Back Camera", "camera2 0, facing back", "FaceTime HD Camera", ""])("%s is not", (l) => expect(isVirtualCameraLabel(l)).toBe(false));
});
