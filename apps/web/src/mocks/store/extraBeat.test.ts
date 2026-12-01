import type { CaptureMeta } from "@refundguard/contracts/types";
import { describe, expect, it } from "vitest";
import { contractErrors } from "@/lib/contracts";
import { decide, requestDetail } from "./inbox";
import { createRequest } from "./request";
import { completeBeat, getSession, nextBeat, recordUpload, uploadUrls } from "./session";
import { LIMITS } from "./state";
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

function start() {
  const f = fixture();
  f.state.settings.scenario = "extra_beat";
  f.state.settings.latency = "fast";
  const { requestId, dev } = createRequest(f.state, f.ctx, SHOP, {
    order_code: "DH-7K2Q9M",
    buyer_name: "Minh",
    buyer_email: "minh@example.com",
    consent: true,
    items: [{ item_id: "i1", complaint_text: "Bình bị mẻ ở miệng bình." }],
  });
  const step = (ms: number) => {
    f.tick(ms);
    settle(f.state, f.ctx);
  };
  return { ...f, rid: requestId, dev, step };
}

type F = ReturnType<typeof start>;

function shoot(f: F, index: number) {
  nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true });
  const urls = uploadUrls(f.state, f.ctx, f.rid, f.dev, index);
  urls.frames.forEach((fr) => recordUpload(f.state, f.ctx, fr.upload_url, 1000));
  return completeBeat(f.state, f.ctx, f.rid, f.dev, index, { attempt: urls.attempt, capture_meta: meta(new Date(f.ctx.now).toISOString()) });
}

/** Initial beats done and first verdict settled: the session waits for one extra beat (index 4). */
function toExtraPending(f: F) {
  for (const i of [1, 2, 3]) shoot(f, i);
  expect(getSession(f.state, f.ctx, f.rid, f.dev).status).toBe("assessing");
  f.step(LIMITS.verdictLatencyMs.fast + 1);
}

describe("extra beat (P1) in the mock", () => {
  it("open → assessing → extra_pending → complete, then a new verdict with the extra image", () => {
    const f = start();
    expect(getSession(f.state, f.ctx, f.rid, f.dev)).toMatchObject({ status: "open", extra_items: [] });
    toExtraPending(f);
    const s = getSession(f.state, f.ctx, f.rid, f.dev);
    expect(contractErrors("buyer_session", s)).toEqual([]);
    expect(s).toMatchObject({ status: "extra_pending", extra_items: [{ item_label: expect.any(String), quantity: 1 }] });
    expect(Date.parse(s.extra_expires_at!) - Date.parse(s.server_now!)).toBe(LIMITS.extraWindowMs);
    expect(s.beats.map((b) => b.index)).toEqual([1, 2, 3, 4]);

    const seller = requestDetail(f.state, f.ctx, SHOP, f.rid);
    expect(contractErrors("request_detail", seller)).toEqual([]);
    expect(seller).toMatchObject({ status: "awaiting_extra", label: "need_more_evidence" });
    expect(seller.items[0]!.extra_beat).toEqual({ status: "pending", target_signal: "damage_consistency", beat_index: 4 });
    expect(seller.log.map((l) => l.action)).toContain("extra_beat_requested");

    const beat = nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true });
    expect(beat).toMatchObject({ index: 4, role: "extra", template_id: "extra_damage_angle" });
    expect(beat.instruction_vi).not.toMatch(/[{}]/);
    expect(shoot(f, 4).next).toBe("done");
    expect(getSession(f.state, f.ctx, f.rid, f.dev).status).toBe("complete");
    expect(requestDetail(f.state, f.ctx, SHOP, f.rid).status).toBe("assessing");

    f.step(LIMITS.verdictLatencyMs.fast + 1);
    const done = requestDetail(f.state, f.ctx, SHOP, f.rid);
    expect(contractErrors("request_detail", done)).toEqual([]);
    expect(done.status).toBe("ready");
    expect(done.items[0]!.extra_beat?.status).toBe("done");
    expect(done.items[0]!.label).toBe("trusted");
    expect(done.items[0]!.evidence_images.map((e) => e.slot)).toContain("extra");
    expect(done.capture.at(-1)).toMatchObject({ index: 4, role: "extra" });
  });

  it("the seller deciding cancels the pending beat; the buyer then gets session_complete", () => {
    const f = start();
    toExtraPending(f);
    nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true });
    const d = decide(f.state, f.ctx, SHOP, f.rid, { items: [{ item_id: "i1", decision: "refund", note: null }] });
    expect(d.status).toBe("ready");
    expect(d.items[0]!.extra_beat?.status).toBe("cancelled");
    expect(d.log.map((l) => l.action)).toContain("extra_beat_cancelled");
    expect(getSession(f.state, f.ctx, f.rid, f.dev).status).toBe("complete");
    expect(() => uploadUrls(f.state, f.ctx, f.rid, f.dev, 4)).toThrow(expect.objectContaining({ code: "session_complete" }));
    expect(() => nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true })).toThrow(expect.objectContaining({ code: "session_complete" }));
  });

  it("after 10 minutes the line keeps its first verdict and the session completes", () => {
    const f = start();
    toExtraPending(f);
    f.step(LIMITS.extraWindowMs + 1);
    expect(getSession(f.state, f.ctx, f.rid, f.dev)).toMatchObject({ status: "complete", extra_expires_at: null, extra_items: [] });
    const d = requestDetail(f.state, f.ctx, SHOP, f.rid);
    expect(d).toMatchObject({ status: "ready", extra_deadline_at: null });
    expect(d.items[0]!.extra_beat?.status).toBe("expired");
    expect(d.items[0]!.label).toBe("need_more_evidence");
  });

  it("other scenarios keep the flag-off session: no P1 fields, complete right after the last beat", () => {
    const f = start();
    f.state.requests[f.rid]!.scenario = "all_pass";
    for (const i of [1, 2, 3]) shoot(f, i);
    const s = getSession(f.state, f.ctx, f.rid, f.dev);
    expect(s.status).toBe("complete");
    expect(s).not.toHaveProperty("server_now");
    expect(s).not.toHaveProperty("extra_items");
  });
});
