/** G3: the tracking URL is only returned at creation/rotation, so the web keeps it per request code. */
const KEY = "rg.trackingLinks";

function read(): Record<string, string> {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? "{}") as Record<string, string>;
  } catch {
    return {};
  }
}

export function saveTrackingUrl(code: string, url: string): void {
  try {
    localStorage.setItem(KEY, JSON.stringify({ ...read(), [code]: url }));
  } catch {
    /* storage unavailable */
  }
}

export function getTrackingUrl(code: string): string | null {
  return read()[code] ?? null;
}
