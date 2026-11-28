import { describe, expect, it } from "vitest";
import { contractErrors } from "@/lib/contracts";
import { createMetaCollector } from "./metaCollector";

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
const track = (settings: MediaTrackSettings, label = "Back Camera") =>
  ({ label, getSettings: () => settings }) as unknown as MediaStreamTrack;

describe("createMetaCollector", () => {
  it("hiddenCount counts hidden transitions since markStepShown", () => {
    const doc = fakeDoc();
    const c = createMetaCollector({ doc, now: () => new Date("2026-11-29T08:00:00.000Z"), ua: "iPhone" });
    doc.set("hidden");
    doc.set("visible");
    c.markStepShown();
    doc.set("hidden");
    doc.set("visible");
    doc.set("hidden");
    expect(c.snapshot().hidden_count).toBe(2);
  });

  it("snapshot is snake_case CaptureMeta and valid against the contract", () => {
    const c = createMetaCollector({ doc: fakeDoc(), now: () => new Date("2026-11-29T08:00:00.000Z"), ua: "Mozilla/5.0 (iPhone)" });
    c.setTrack(track({ facingMode: "environment", width: 1920, height: 1080 }, ""));
    const m = c.snapshot();
    expect(m).toMatchObject({ camera_label: "", facing_mode: "environment", track_width: 1920, track_height: 1080, device_is_mobile: true });
    expect(contractErrors("capture_meta", m)).toEqual([]);
  });

  it("facingMode maps unknown and restart flag resets per step", () => {
    const c = createMetaCollector({ doc: fakeDoc(), now: () => new Date(), ua: "Mozilla/5.0 (Macintosh)" });
    c.setTrack(track({ facingMode: "left" as never }));
    c.onRestart();
    expect(c.snapshot()).toMatchObject({ facing_mode: "unknown", camera_restarted: true, device_is_mobile: false });
    c.markStepShown();
    expect(c.snapshot().camera_restarted).toBe(false);
  });
});
