import { devValidate } from "./devValidate";
import { ENDPOINTS, fillPath, type EndpointId, type QueryOf, type ReqOf, type ResOf } from "./endpoints";
import { errorFromBody, networkError } from "./errors";

export type { EndpointId, ReqOf, ResOf } from "./endpoints";

type Opts<Id extends EndpointId> = {
  params?: Record<string, string | number>;
  query?: [QueryOf<Id>] extends [never] ? never : QueryOf<Id>;
  signal?: AbortSignal;
} & ([ReqOf<Id>] extends [never] ? { body?: never } : { body: ReqOf<Id> });

async function readJson(res: Response): Promise<unknown> {
  try {
    return await res.json();
  } catch {
    return undefined;
  }
}

/** The only way the web app calls /api: same-origin cookies, JSON in and out, errors as ApiError. */
export async function api<Id extends EndpointId>(id: Id, opts: Opts<Id>): Promise<ResOf<Id>> {
  const spec = ENDPOINTS[id];
  let url = fillPath(spec.path, opts.params);
  if (opts.query) {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(opts.query as Record<string, unknown>)) if (v != null && v !== "") q.set(k, String(v));
    const s = q.toString();
    if (s) url += `?${s}`;
  }
  const hasBody = opts.body !== undefined;
  let res: Response;
  try {
    res = await globalThis.fetch(new URL(url, globalThis.location?.origin ?? "http://localhost").toString(), {
      method: spec.method,
      credentials: "same-origin",
      // Safari keeps a 410 without cache headers for a year (F2b). The server says no-store too, but that cannot
      // clear an answer an earlier visit already stored; only the request can skip the HTTP cache.
      cache: "no-store",
      headers: hasBody ? { "Content-Type": "application/json" } : undefined,
      body: hasBody ? JSON.stringify(opts.body) : undefined,
      signal: opts.signal,
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw networkError();
  }
  if (res.status === 204) return undefined as ResOf<Id>;
  const body = await readJson(res);
  if (!res.ok) throw errorFromBody(res.status, body);
  if (spec.res) devValidate(spec.res, body, id);
  return body as ResOf<Id>;
}
