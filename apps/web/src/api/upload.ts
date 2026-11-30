/** PUT one JPEG frame to its presigned URL (S3, or the mock). Not an /api call, so it lives outside api(). */
export async function putFrame(url: string, blob: Blob, contentType = "image/jpeg"): Promise<void> {
  let res: Response;
  try {
    res = await globalThis.fetch(url, { method: "PUT", headers: { "Content-Type": contentType }, body: blob });
  } catch {
    throw new UploadError("network");
  }
  if (!res.ok) throw new UploadError(res.status === 403 ? "expired" : "failed", res.status);
}

export class UploadError extends Error {
  override name = "UploadError";
  /** HTTP status of the PUT; 0 when the request never got an answer. */
  constructor(
    readonly kind: "network" | "expired" | "failed",
    readonly status = 0,
  ) {
    super(`frame upload ${kind}${status ? ` (${status})` : ""}`);
  }
}

/** Vietnamese text for a failed PUT (kind "failed"). 404 = the request reached the host: the mock no longer controls the page. */
export function uploadFailedVi(e: UploadError): string {
  const base = `Tải ảnh lên không thành công (mã ${e.status}).`;
  return e.status === 404 ? `${base} Tải lại trang rồi chụp tiếp nhịp này.` : `${base} Chụp lại nhịp này.`;
}
