import { isApiError } from "@/api/errors";
import type { EndReason } from "./captureMachine";

/** What the capture page does with an API error: finish (/done), end the session, or stay (null). */
export function routeForError(e: unknown): "done" | Exclude<EndReason, "complete"> | null {
  if (isApiError(e, "session_complete")) return "done";
  if (isApiError(e, "session_moved")) return "moved";
  if (isApiError(e, "session_expired")) return "expired";
  if (isApiError(e, "unauthenticated")) return "other";
  return null;
}
