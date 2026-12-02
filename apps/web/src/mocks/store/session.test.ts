import type { CaptureMeta } from "@refundguard/contracts/types";
import { describe, expect, it } from "vitest";
import { contractErrors } from "@/lib/contracts";
import { createRequest } from "./request";
import type { Scenario } from "./state";
import { completeBeat, getSession, nextBeat, recordUpload, uploadUrls } from "./session";
import { fixture } from "./testkit";
import { settle } from "./verdict";

const SHOP = "k7m4q2xa";
const meta = (at: string): CaptureMeta => ({
  beat_shown_at_client: at,
  frame_captured_at_client: [at, at, at],
  camera_label: "Back Camera",
  facing_mode: "environment",
  track_width: 1920,
  track_height: 1080,
  device_is_mobile: true,
  hidden_count: 0,
  camera_restarted: false,
  user_agent: "test",
});

function start(scenario: Scenario = "all_pass") {
  const f = fixture();
  f.state.settings.scenario = scenario;
  const { requestId, dev } = createRequest(f.state, f.ctx, SHOP, {
    order_code: "DH-7K2Q9M",
    buyer_name: "Minh",
    buyer_email: "minh@example.com",
    consent: true,
    items: [{ item_id: "i1", complaint_text: "Bình bị mẻ ở miệng bình." }],
  });
  return { ...f, rid: requestId, dev };
}

/** Uploads 3 frames for the open attempt and completes it. */
function shoot(f: ReturnType<typeof start>, index: number, sizes = [1000, 1000, 1000]) {
  const urls = uploadUrls(f.state, f.ctx, f.rid, f.dev, index);
  urls.frames.forEach((fr, i) => recordUpload(f.state, f.ctx, fr.upload_url, sizes[i]!));
  return completeBeat(f.state, f.ctx, f.rid, f.dev, index, { attempt: urls.attempt, capture_meta: meta(new Date(f.ctx.now).toISOString()) });
}

describe("capture session", () => {
  it("next is idempotent while issued", () => {
    const f = start();
    const a = nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true });
    f.tick(3000);
    const b = nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true });
    expect(b).toEqual({ ...a, server_now: new Date(f.ctx.now).toISOString() });
    expect(contractErrors("beat_view", b)).toEqual([]);
    expect(a.index).toBe(1);
    expect(Date.parse(a.deadline_at) - Date.parse(a.issued_at)).toBe(20_000);
  });

  it("requires camera_ready", () => {
    const f = start();
    expect(() => nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: false as true })).toThrow(expect.objectContaining({ code: "validation_failed" }));
  });

  it("abandoned beat becomes late on next", () => {
    const f = start();
    const a = nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true });
    f.tick(26_000);
    const b = nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true });
    expect(b.index).toBe(1);
    expect(b.attempt).toBe(2);
    expect(b.deadline_at).not.toBe(a.deadline_at);
    expect(f.state.sessions[f.rid]!.beats[0]!.attempts[0]!.outcome).toBe("late");
  });

  it("upload urls expire at deadline+5s", () => {
    const f = start();
    const v = nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true });
    const urls = uploadUrls(f.state, f.ctx, f.rid, f.dev, 1);
    expect(Date.parse(urls.expires_at)).toBe(Date.parse(v.deadline_at) + 5000);
    expect(urls.frames.map((x) => x.frame_index)).toEqual([0, 1, 2]);
    expect(contractErrors("beat_upload_urls", urls)).toEqual([]);
    expect(() => uploadUrls(f.state, f.ctx, f.rid, f.dev, 2)).toThrow(expect.objectContaining({ code: "beat_not_ready" }));
  });

  it("three passes → done → assessing", () => {
    const f = start();
    for (const i of [1, 2, 3]) {
      nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true });
      const r = shoot(f, i);
      expect(r).toMatchObject({ index: i, outcome: "pass", next: i === 3 ? "done" : "next_beat" });
      expect(contractErrors("beat_complete_result", r)).toEqual([]);
    }
    expect(f.state.requests[f.rid]!.status).toBe("assessing");
    expect(getSession(f.state, f.ctx, f.rid, f.dev).status).toBe("complete");
    expect(() => nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true })).toThrow(expect.objectContaining({ code: "session_complete" }));
  });

  it("attempt 2 has new params; fails beat after 2 non-pass and moves on", () => {
    const f = start("wrong_gesture_twice");
    const a1 = nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true });
    expect(shoot(f, 1)).toMatchObject({ outcome: "fail", next: "retry", attempts_left: 1 });
    const a2 = nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true });
    expect(a2.attempt).toBe(2);
    const beat = f.state.sessions[f.rid]!.beats[0]!;
    expect(beat.attempts[1]!.params).not.toEqual(beat.attempts[0]!.params);
    expect(a2.instruction_vi).not.toBe(a1.instruction_vi);
    expect(shoot(f, 1)).toMatchObject({ outcome: "fail", next: "next_beat", attempts_left: 0 });
    expect(beat.status).toBe("failed");
    expect(nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true }).index).toBe(2);
  });

  it("service_busy not counted", () => {
    const f = start("service_busy_once");
    const v1 = nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true });
    expect(shoot(f, 1)).toMatchObject({ outcome: "unclear", hint_vi: "Hệ thống đang bận", next: "retry", attempts_left: 2 });
    f.tick(1000);
    const v2 = nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true });
    expect(v2.attempt).toBe(1);
    expect(v2.instruction_vi).toBe(v1.instruction_vi);
    expect(Date.parse(v2.deadline_at)).toBeGreaterThan(Date.parse(v1.deadline_at));
    expect(shoot(f, 1)).toMatchObject({ outcome: "pass", next: "next_beat" });
  });

  it("late upload counts as late attempt", () => {
    const f = start();
    nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true });
    const urls = uploadUrls(f.state, f.ctx, f.rid, f.dev, 1);
    urls.frames.forEach((fr) => recordUpload(f.state, f.ctx, fr.upload_url, 1000));
    f.tick(26_000);
    expect(completeBeat(f.state, f.ctx, f.rid, f.dev, 1, { attempt: 1, capture_meta: meta(new Date(f.ctx.now).toISOString()) })).toMatchObject({
      outcome: "late",
      next: "retry",
    });
  });

  it("frames_missing and frame_too_large", () => {
    const f = start();
    nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true });
    const urls = uploadUrls(f.state, f.ctx, f.rid, f.dev, 1);
    recordUpload(f.state, f.ctx, urls.frames[0]!.upload_url, 1000);
    expect(() => completeBeat(f.state, f.ctx, f.rid, f.dev, 1, { attempt: 1, capture_meta: meta("2026-11-29T08:00:01.000Z") })).toThrow(
      expect.objectContaining({ code: "frames_missing" }),
    );
    recordUpload(f.state, f.ctx, urls.frames[1]!.upload_url, 1000);
    recordUpload(f.state, f.ctx, urls.frames[2]!.upload_url, 1_600_000);
    expect(() => completeBeat(f.state, f.ctx, f.rid, f.dev, 1, { attempt: 1, capture_meta: meta("2026-11-29T08:00:01.000Z") })).toThrow(
      expect.objectContaining({ code: "frame_too_large" }),
    );
  });

  it("another device gets session_moved", () => {
    const f = start();
    expect(() => nextBeat(f.state, f.ctx, f.rid, "other-device", { camera_ready: true })).toThrow(expect.objectContaining({ status: 409, code: "session_moved" }));
  });

  it("session expires after 30 minutes", () => {
    const f = start();
    f.tick(31 * 60 * 1000);
    expect(() => nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true })).toThrow(expect.objectContaining({ code: "session_expired" }));
  });

  it("a capture past 30 minutes ends as capture_expired and frees its line, without the buyer coming back (F3)", () => {
    const f = start();
    const order = f.state.orders.find((o) => o.order_code === "DH-7K2Q9M")!;
    expect(order.active_requests["i1"]).toBe(f.rid);
    f.tick(29 * 60 * 1000);
    settle(f.state, f.ctx);
    expect(f.state.requests[f.rid]!.status).toBe("capturing");
    expect(order.active_requests["i1"]).toBe(f.rid);
    f.tick(2 * 60 * 1000);
    settle(f.state, f.ctx);
    expect(f.state.requests[f.rid]!.status).toBe("capture_expired");
    expect(order.active_requests["i1"]).toBeUndefined();
    expect(f.state.requests[f.rid]!.log.filter((e) => e.action === "capture_expired")).toHaveLength(1);
    settle(f.state, f.ctx);
    expect(f.state.requests[f.rid]!.log.filter((e) => e.action === "capture_expired")).toHaveLength(1);
  });
});

describe("virtual camera (B5)", () => {
  it("a virtual camera label flags the request for the virtual_camera verdict", () => {
    const f = start();
    nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true });
    const urls = uploadUrls(f.state, f.ctx, f.rid, f.dev, 1);
    urls.frames.forEach((fr) => recordUpload(f.state, f.ctx, fr.upload_url, 1000));
    completeBeat(f.state, f.ctx, f.rid, f.dev, 1, { attempt: 1, capture_meta: { ...meta(new Date(f.ctx.now).toISOString()), camera_label: "OBS Virtual Camera" } });
    expect(f.state.requests[f.rid]!.scenario).toBe("virtual_camera");
  });
});

describe("busy retry (review fix)", () => {
  it("frames from the busy try do not count for the retry", () => {
    const f = start("service_busy_once");
    nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true });
    shoot(f, 1);
    nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true });
    expect(() => completeBeat(f.state, f.ctx, f.rid, f.dev, 1, { attempt: 1, capture_meta: meta(new Date(f.ctx.now).toISOString()) })).toThrow(
      expect.objectContaining({ code: "frames_missing" }),
    );
  });
});

describe("multi-item session", () => {
  it("each beat names its units; the last one is the rotate beat", () => {
    const f = fixture();
    const { requestId: rid, dev } = createRequest(f.state, f.ctx, SHOP, {
      order_code: "DH-CUP2X2",
      buyer_name: "Minh",
      buyer_email: "minh@example.com",
      consent: true,
      items: [
        { item_id: "i1", complaint_text: "Cốc bị nứt ở quai." },
        { item_id: "i2", complaint_text: "Tai nghe bị mẻ ở vỏ." },
      ],
    });
    const g = { ...f, rid, dev };
    const session = getSession(f.state, f.ctx, rid, dev);
    expect(session.beats).toHaveLength(4);
    expect(contractErrors("buyer_session", session)).toEqual([]);
    expect(session.items).toEqual([
      { item_label: "Cốc gốm men lam", quantity: 2 },
      { item_label: "Tai nghe không dây", quantity: 1 },
    ]);
    const seen: { role: string; labels: string[] }[] = [];
    for (let i = 1; i <= 4; i++) {
      const v = nextBeat(f.state, f.ctx, rid, dev, { camera_ready: true });
      expect(contractErrors("beat_view", v)).toEqual([]);
      seen.push({ role: v.role, labels: v.item_labels });
      expect(v.item_quantities).toEqual(v.item_labels.map((l) => (l === "Cốc gốm men lam" ? 2 : 1)));
      expect(v.instruction_vi).toContain(v.item_labels[0]!);
      shoot(g, i);
    }
    expect(seen.slice(0, 3)).toEqual([
      { role: "overview", labels: ["Cốc gốm men lam", "Tai nghe không dây"] },
      { role: "closeup", labels: ["Cốc gốm men lam"] },
      { role: "closeup", labels: ["Tai nghe không dây"] },
    ]);
    expect(seen[3]!.role).toBe("rotate");
    expect(getSession(f.state, f.ctx, rid, dev).status).toBe("complete");
  });
});
