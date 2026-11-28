import type { components, paths } from "@refundguard/contracts/bff";
import createClient, { type Middleware } from "openapi-fetch";
import { ApiError, type ErrorCode } from "./errors";

/** Schema types generated from contracts/bff.openapi.yaml. */
export type S<K extends keyof components["schemas"]> = components["schemas"][K];

export const REQUESTED_WITH = "rg-web";

const requestedWith: Middleware = {
  onRequest({ request }) {
    if (request.method !== "GET" && request.method !== "HEAD") request.headers.set("X-Requested-With", REQUESTED_WITH);
    return request;
  },
};

export function createApi(baseUrl: string = globalThis.location?.origin ?? "") {
  const client = createClient<paths>({
    baseUrl,
    credentials: "same-origin",
    // Resolve fetch per call so MSW (and tests) can patch it after the client is created.
    fetch: (req) => globalThis.fetch(req),
  });
  client.use(requestedWith);
  return client;
}

export const api = createApi();

type Envelope = S<"ErrorEnvelope">;

function isEnvelope(v: unknown): v is Envelope {
  return typeof v === "object" && v !== null && "error" in v && typeof (v as Envelope).error?.code === "string";
}

/** Awaits an openapi-fetch call and returns its data, or throws ApiError (envelope) / NETWORK_ERROR. */
export async function unwrap<T>(call: Promise<{ data?: T; error?: unknown; response: Response }>): Promise<T> {
  let result: { data?: T; error?: unknown; response: Response };
  try {
    result = await call;
  } catch (e) {
    throw new ApiError(0, "NETWORK_ERROR", e instanceof Error ? e.message : "network error");
  }
  const { data, error, response } = result;
  if (response.ok) return data as T;
  if (isEnvelope(error)) {
    const { code, message, details } = error.error;
    throw new ApiError(response.status, code as ErrorCode, message, details ?? {});
  }
  throw new ApiError(response.status, "NETWORK_ERROR", `HTTP ${response.status}`);
}
