export type CameraSupport = "ok" | "no_api" | "no_device" | "denied";

/** Cheap check before W-10: is there any camera at all? (Permission is only requested at W-13.) */
export async function detectCameraSupport(md: MediaDevices | undefined = navigator.mediaDevices): Promise<CameraSupport> {
  if (!md?.getUserMedia || !md.enumerateDevices) return "no_api";
  try {
    const devices = await md.enumerateDevices();
    return devices.some((d) => d.kind === "videoinput") ? "ok" : "no_device";
  } catch {
    return "no_device";
  }
}

/** Maps a getUserMedia rejection to the W-16 fallback reason (null = transient, retry instead). */
export function classifyCameraError(err: unknown): Exclude<CameraSupport, "ok"> | null {
  const name = err instanceof DOMException || err instanceof Error ? err.name : "";
  if (name === "NotAllowedError" || name === "SecurityError") return "denied";
  if (name === "NotFoundError" || name === "OverconstrainedError") return "no_device";
  return null; // NotReadableError / AbortError: camera busy → retry toast
}

export function isInAppBrowser(ua: string = navigator.userAgent): boolean {
  return /FBAN|FBAV|Instagram|Line\/|Zalo|GSA\/|Gmail|; wv\)/i.test(ua);
}

export function isMobileUa(ua: string = navigator.userAgent): boolean {
  return /Android|iPhone|iPad|iPod|Mobile/i.test(ua);
}
