export class CaptureTooLargeError extends Error {
  override name = "CaptureTooLargeError";
}
export class CaptureNotReadyError extends Error {
  override name = "CaptureNotReadyError";
}

export interface CanvasLike {
  width: number;
  height: number;
  getContext(id: "2d"): { drawImage(src: CanvasImageSource, x: number, y: number, w: number, h: number): void } | null;
  toBlob(cb: (b: Blob | null) => void, type: string, quality: number): void;
}

export interface FrameLimits {
  maxLong: number;
  maxShort: number;
  maxBytes: number;
}

/** docs/contracts/api.md §6 step 3: long edge ≤ 1024 px, short edge ≤ 768 px, JPEG ≤ 1.5 MB. */
export const FRAME_LIMITS: FrameLimits = { maxLong: 1024, maxShort: 768, maxBytes: 1_500_000 };

export function scaledSize(w: number, h: number, limits: Pick<FrameLimits, "maxLong" | "maxShort">): { width: number; height: number } {
  const k = Math.min(1, limits.maxLong / Math.max(w, h), limits.maxShort / Math.min(w, h));
  return { width: Math.round(w * k), height: Math.round(h * k) };
}

const QUALITIES = [0.85, 0.75, 0.65, 0.55, 0.5];

/** Video frame → JPEG within the frame limits (quality steps down 0.85 → 0.5). */
export async function captureJpeg(
  video: Pick<HTMLVideoElement, "videoWidth" | "videoHeight"> & CanvasImageSource,
  limits: FrameLimits = FRAME_LIMITS,
  canvas: CanvasLike = document.createElement("canvas"),
): Promise<Blob> {
  const maxBytes = limits.maxBytes;
  if (!video.videoWidth || !video.videoHeight) throw new CaptureNotReadyError("video has no frame yet");
  const { width, height } = scaledSize(video.videoWidth, video.videoHeight, limits);
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new CaptureNotReadyError("2d context unavailable");
  ctx.drawImage(video, 0, 0, width, height);
  for (const q of QUALITIES) {
    const blob = await new Promise<Blob | null>((res) => canvas.toBlob(res, "image/jpeg", q));
    if (blob && blob.size <= maxBytes) return blob;
  }
  throw new CaptureTooLargeError(`JPEG over ${maxBytes} bytes at q=0.5`);
}
