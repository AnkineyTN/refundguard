import { describe, expect, it } from "vitest";
import type { S } from "@/api/client";
import { captureReducer, initialCapture, type CaptureEvent, type CaptureState } from "./captureMachine";

const step = (attemptNo = 1): S<"NextStepResponse"> => ({
  stepId: "s0",
  index: 0,
  kind: "code_with_product",
  attemptNo,
  instructionVi: "Viết mã K7M4…",
  params: { code: attemptNo === 1 ? "K7M4" : "PX3A" },
  timeLimitS: 60,
  issuedAt: "2026-11-29T08:00:00.000Z",
  deadlineAt: "2026-11-29T08:01:00.000Z",
  serverNow: "2026-11-29T08:00:00.000Z",
});
const result = (r: Partial<S<"FrameResult">>): S<"FrameResult"> => ({
  attemptNo: 1,
  outcome: "pass",
  hintVi: null,
  stepStatus: "passed",
  next: "next_step",
  challengeStatus: "active",
  ...r,
});
const run = (events: CaptureEvent[], from: CaptureState = initialCapture) => events.reduce(captureReducer, from);
const live = () => run([{ type: "START" }, { type: "STEP_LOADED", step: step() }, { type: "STREAM_READY" }]);

describe("captureReducer", () => {
  it("idle → starting → live needs both stream and step, in either order", () => {
    expect(run([{ type: "START" }]).phase).toBe("starting");
    expect(run([{ type: "START" }, { type: "STREAM_READY" }]).phase).toBe("starting");
    expect(live().phase).toBe("live");
    expect(run([{ type: "START" }, { type: "STREAM_READY" }, { type: "STEP_LOADED", step: step() }]).phase).toBe("live");
  });

  it("capture → upload → result; a second CAPTURE while uploading is ignored (Review Focus 5)", () => {
    let s = run([{ type: "CAPTURE" }, { type: "ENCODED" }], live());
    expect(s.phase).toBe("uploading");
    s = captureReducer(s, { type: "CAPTURE" });
    expect(s.phase).toBe("uploading");
    s = captureReducer(s, { type: "UPLOAD_DONE", result: result({}) });
    expect(s).toMatchObject({ phase: "result", result: { outcome: "pass" } });
  });

  it("422 late goes to result late", () => {
    const s = run([{ type: "CAPTURE" }, { type: "ENCODED" }, { type: "UPLOAD_DONE", result: result({ outcome: "late", next: "retry", stepStatus: "issued" }) }], live());
    expect(s).toMatchObject({ phase: "result", result: { outcome: "late" } });
  });

  it("retry requires next-step before live", () => {
    let s = run([{ type: "CAPTURE" }, { type: "ENCODED" }, { type: "UPLOAD_DONE", result: result({ outcome: "fail", next: "retry" }) }], live());
    expect(captureReducer(s, { type: "CAPTURE" }).phase).toBe("result");
    s = captureReducer(s, { type: "STEP_LOADED", step: step(2) });
    expect(s).toMatchObject({ phase: "live", result: null, step: { attemptNo: 2, params: { code: "PX3A" } } });
  });

  it("network failure returns to live with an error and no result", () => {
    const s = run([{ type: "CAPTURE" }, { type: "ENCODED" }, { type: "UPLOAD_FAILED", message: "Mất kết nối" }], live());
    expect(s).toMatchObject({ phase: "live", error: "Mất kết nối", result: null });
  });

  it("track ended while hidden restarts and comes back live (Review Focus 4)", () => {
    let s = captureReducer(live(), { type: "STREAM_ENDED" });
    expect(s).toMatchObject({ phase: "starting", streamReady: false });
    s = captureReducer(s, { type: "STREAM_READY" });
    expect(s.phase).toBe("live");
  });

  it("permission denied → unavailable (W-16); busy camera → idle with message", () => {
    expect(run([{ type: "START" }, { type: "STREAM_FAILED", reason: "denied" }])).toMatchObject({ phase: "unavailable", unavailable: "denied" });
    expect(run([{ type: "START" }, { type: "STREAM_FAILED", reason: null, message: "Camera bận" }])).toMatchObject({ phase: "idle", error: "Camera bận" });
  });

  it("COMPLETED → done", () => {
    expect(captureReducer(live(), { type: "COMPLETED" }).phase).toBe("done");
  });
});
