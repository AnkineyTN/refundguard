/** PUT one JPEG frame to its presigned URL (S3, or the mock). Not an /api call, so it lives outside api(). */
export async function putFrame(url: string, blob: Blob, contentType = "image/jpeg"): Promise<void> {
  let res: Response;
  try {
    res = await globalThis.fetch(url, { method: "PUT", headers: { "Content-Type": contentType }, body: blob });
  } catch {
    throw new UploadError("network");
  }
  if (!res.ok) throw new UploadError(res.status === 403 ? "expired" : "failed");
}

export class UploadError extends Error {
  override name = "UploadError";
  constructor(readonly kind: "network" | "expired" | "failed") {
    super(`frame upload ${kind}`);
  }
}
