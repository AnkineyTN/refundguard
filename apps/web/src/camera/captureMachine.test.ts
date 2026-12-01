import type { BeatCompleteResult, BeatView } from "@refundguard/contracts/types";
import { describe, expect, it } from "vitest";
import { captureReducer, initialCapture, type CaptureEvent, type CaptureState } from "./captureMachine";

const beat = (index: number, attempt = 1): BeatView => ({
  index,
  role: "overview",
  attempt,
  max_attempts: 2,
  template_id: "overview_fingers",
  product_names: ["Bình gốm men lam"],
  item_labels: ["Bình gốm men lam"],
  item_quantities: [1],
  instruction_vi: "Giơ 3 ngón tay bên trái sản phẩm.",
  time_limit_s: 20,
  issued_at: "2026-11-29T08:00:00.000Z",
  deadline_at: "2026-11-29T08:00:20.000Z",
  server_now: "2026-11-29T08:00:00.050Z",
});
const result = (over: Partial<BeatCompleteResult>): BeatCompleteResult => ({
  index: 1,
  attempt: 1,
  outcome: "pass",
  hint_vi: null,
  next: "next_beat",
  attempts_left: 1,
  ...over,
});
const run = (events: CaptureEvent[], from: CaptureState = initialCapture) => events.reduce(captureReducer, from);
const live = () => run([{ type: "START" }, { type: "STREAM_READY" }, { type: "BEAT_LOADED", beat: beat(1) }]);

describe("captureReducer", () => {
  it("live needs both the stream and an issued beat", () => {
    expect(run([{ type: "START" }, { type: "STREAM_READY" }]).phase).toBe("starting");
    expect(live().phase).toBe("live");
  });

  it("capture → uploading → checking → result", () => {
    const s = run([{ type: "CAPTURE" }, { type: "FRAMES_READY" }, { type: "UPLOADED" }, { type: "CHECKED", result: result({}) }], live());
    expect(s.phase).toBe("result");
    expect(s.result?.next).toBe("next_beat");
  });

  it("retry restarts at issuing with attempt 2", () => {
    const r = run([{ type: "CAPTURE" }, { type: "FRAMES_READY" }, { type: "UPLOADED" }, { type: "CHECKED", result: result({ outcome: "fail", next: "retry" }) }], live());
    const issuing = captureReducer(r, { type: "REQUEST_BEAT" });
    expect(issuing.phase).toBe("issuing");
    const again = captureReducer(issuing, { type: "BEAT_LOADED", beat: beat(1, 2) });
    expect(again).toMatchObject({ phase: "live", result: null, beat: { attempt: 2 } });
  });

  it("next: done → done", () => {
    const r = run([{ type: "CAPTURE" }, { type: "FRAMES_READY" }, { type: "UPLOADED" }, { type: "CHECKED", result: result({ index: 3, next: "done" }) }], live());
    expect(captureReducer(r, { type: "COMPLETED" }).phase).toBe("done");
  });

  it("session_moved goes to ended(moved)", () => {
    expect(captureReducer(live(), { type: "ENDED", reason: "moved" })).toMatchObject({ phase: "ended", ended: "moved" });
  });

  it("upload failure returns to live with an error and keeps the beat", () => {
    const s = run([{ type: "CAPTURE" }, { type: "FRAMES_READY" }, { type: "FAILED", message: "Mất mạng" }], live());
    expect(s).toMatchObject({ phase: "live", error: "Mất mạng", beat: { index: 1 } });
  });

  it("stream end mid-beat goes back to starting and recovers", () => {
    const s = captureReducer(live(), { type: "STREAM_ENDED" });
    expect(s.phase).toBe("starting");
    expect(captureReducer(s, { type: "STREAM_READY" }).phase).toBe("live");
  });

  it("camera unavailable shows the handoff", () => {
    expect(run([{ type: "START" }, { type: "STREAM_FAILED", reason: "no_device" }])).toMatchObject({ phase: "unavailable", unavailable: "no_device" });
  });
});

describe("late beat (review fix)", () => {
  it("BEAT_EXPIRED leaves live and drops the old beat so Chụp cannot fire on it", () => {
    const s = run([{ type: "CAPTURE" }, { type: "FRAMES_READY" }, { type: "BEAT_EXPIRED", message: "Đã quá thời gian cho nhịp này." }], live());
    expect(s).toMatchObject({ phase: "issuing", beat: null, error: "Đã quá thời gian cho nhịp này." });
    expect(captureReducer(s, { type: "CAPTURE" }).phase).toBe("issuing");
    expect(captureReducer(s, { type: "BEAT_LOADED", beat: beat(1, 2) })).toMatchObject({ phase: "live", beat: { attempt: 2 } });
  });
});
