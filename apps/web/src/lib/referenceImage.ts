import { captureJpeg, FRAME_LIMITS } from "@/camera/encode";

/** Seller reference photo → JPEG within the frame limits (PNG and large photos are re-encoded). */
export async function toReferenceJpeg(file: File): Promise<Blob> {
  const bitmap = await createImageBitmap(file);
  try {
    const source = Object.assign(bitmap, { videoWidth: bitmap.width, videoHeight: bitmap.height });
    return await captureJpeg(source as unknown as HTMLVideoElement, FRAME_LIMITS);
  } finally {
    bitmap.close();
  }
}
