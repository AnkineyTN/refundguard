import { describe, expect, it } from "vitest";
import { captureJpeg, CaptureNotReadyError, CaptureTooLargeError, FRAME_LIMITS, scaledSize, type CanvasLike } from "./encode";

function fakeCanvas(sizeAt: (q: number) => number) {
  const draws: number[][] = [];
  const qualities: number[] = [];
  const canvas: CanvasLike = {
    width: 0,
    height: 0,
    getContext: () => ({ drawImage: (_s, x, y, w, h) => draws.push([x, y, w, h]) }),
    toBlob: (cb, type, q) => {
      qualities.push(q);
      cb(new Blob([new Uint8Array(sizeAt(q))], { type }));
    },
  };
  return { canvas, draws, qualities };
}
const video = (w: number, h: number) => ({ videoWidth: w, videoHeight: h }) as unknown as HTMLVideoElement;

describe("captureJpeg", () => {
  it("scales 4000x3000 to 1024x768 (long ≤ 1024, short ≤ 768)", async () => {
    const f = fakeCanvas(() => 1000);
    const blob = await captureJpeg(video(4000, 3000), FRAME_LIMITS, f.canvas);
    expect([f.canvas.width, f.canvas.height]).toEqual([1024, 768]);
    expect(f.draws[0]).toEqual([0, 0, 1024, 768]);
    expect(blob.type).toBe("image/jpeg");
  });

  it("portrait and wide frames respect both edges", () => {
    expect(scaledSize(1080, 1920, FRAME_LIMITS)).toEqual({ width: 576, height: 1024 });
    expect(scaledSize(3000, 4000, FRAME_LIMITS)).toEqual({ width: 768, height: 1024 });
    expect(scaledSize(1920, 1080, FRAME_LIMITS)).toEqual({ width: 1024, height: 576 });
    expect(scaledSize(640, 480, FRAME_LIMITS)).toEqual({ width: 640, height: 480 });
  });

  it("lowers quality until under maxBytes", async () => {
    const f = fakeCanvas((q) => (q > 0.6 ? 3_000_000 : 1_500_000));
    const f2 = { ...FRAME_LIMITS, maxBytes: 2_097_152 };
    const blob = await captureJpeg(video(1280, 720), f2, f.canvas);
    expect(f.qualities).toEqual([0.85, 0.75, 0.65, 0.55]);
    expect(blob.size).toBe(1_500_000);
  });

  it("throws when still too large at q=0.5 or when the video has no frame", async () => {
    const tiny = { ...FRAME_LIMITS, maxBytes: 10 };
    await expect(captureJpeg(video(1280, 720), tiny, fakeCanvas(() => 11).canvas)).rejects.toBeInstanceOf(CaptureTooLargeError);
    await expect(captureJpeg(video(0, 0), tiny, fakeCanvas(() => 1).canvas)).rejects.toBeInstanceOf(CaptureNotReadyError);
  });

  it("default limit is 1.5 MB", () => {
    expect(FRAME_LIMITS).toEqual({ maxLong: 1024, maxShort: 768, maxBytes: 1_500_000 });
  });
});
