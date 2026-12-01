import { delay, HttpResponse } from "msw";
import { getState } from "../store";
import { MockError } from "../store/state";
import { contractBody } from "../store/validate";

export function errorResponse(e: MockError): Response {
  return HttpResponse.json({ error: { code: e.code, message_vi: e.messageVi, details: e.details } }, { status: e.status });
}

/**
 * Runs a handler body; a MockError becomes the api_error_response envelope. Any other exception is a bug of the
 * mock, answered as 500 internal_error with its own message so it never reads like a network failure.
 */
export async function guard(fn: () => Response | Promise<Response>): Promise<Response> {
  try {
    return await fn();
  } catch (e) {
    if (e instanceof MockError) return errorResponse(e);
    console.error("[mock] unexpected error", e);
    const name = e instanceof Error ? e.name : "Error";
    return errorResponse(new MockError(500, "internal_error", `Bản mock gặp lỗi (${name}). Chụp lại nhịp này.`));
  }
}

/** Reads the JSON body without checking it against a schema (400 validation_failed when it is not JSON). */
export async function rawBody(request: Request): Promise<unknown> {
  try {
    return await request.json();
  } catch {
    throw new MockError(400, "validation_failed", "Dữ liệu gửi lên không hợp lệ.", { fields: [{ field: "body", message_vi: "Không đọc được JSON." }] });
  }
}

/** Parses and validates a JSON body against its contract def, like the real API (400 validation_failed). */
export async function body<T>(request: Request, def: string): Promise<T> {
  return contractBody<T>(def, await rawBody(request));
}

/** Simulated network/AI latency; skipped under Vitest. */
export async function latency(kind: "api" | "check"): Promise<void> {
  if (import.meta.env.MODE === "test") return;
  const fast = getState().settings.latency === "fast";
  const ms = kind === "check" ? (fast ? 300 : 2000 + Math.random() * 1000) : fast ? 50 : 150 + Math.random() * 200;
  await delay(ms);
}
