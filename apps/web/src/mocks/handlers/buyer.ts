import type {
  BeatCompleteRequest,
  BuyerRequestCreate,
  HandoffRedeemRequest,
  NextBeatRequest,
  OrderLookupRequest,
} from "@refundguard/contracts/types";
import { createStore, del, get, set } from "idb-keyval";
import { http, HttpResponse } from "msw";
import { getBuyerCookie, setBuyerCookie, type BuyerCookie } from "../jar";
import { transact } from "../store";
import { createHandoff, redeemHandoff } from "../store/handoff";
import { lookupOrder } from "../store/lookup";
import { createRequest } from "../store/request";
import { completeBeat, getSession, nextBeat, parseUploadUrl, recordUpload, uploadUrls } from "../store/session";
import { findShop, MockError } from "../store/state";
import { body, guard, latency } from "./common";

export const blobStore = typeof indexedDB === "undefined" ? undefined : createStore("tk-mock", "blobs");

/**
 * Keeps the frame bytes so the seller page can show them. Best effort: the upload is already recorded, and the
 * verdict page falls back to placeholder art, so a storage failure must never fail the buyer's PUT.
 */
export async function saveFrame(key: string, bytes: ArrayBuffer): Promise<void> {
  try {
    if (blobStore) await set(key, bytes, blobStore);
  } catch (e) {
    console.warn("[mock-s3] frame not stored", key, e);
  }
}

function buyer(): BuyerCookie {
  const c = getBuyerCookie();
  if (!c) throw new MockError(401, "unauthenticated", "Phiên chụp không còn. Mở lại link của shop.");
  return c;
}

const json = (data: unknown, status = 200) => HttpResponse.json(data as object, { status });

export const buyerHandlers = [
  // 18
  http.get("*/api/buyer/shops/:shopId", ({ params }) =>
    guard(async () => {
      await latency("api");
      return json(transact((s) => {
        const shop = findShop(s, String(params.shopId));
        return { shop_id: shop.shop_id, shop_name: shop.shop_name };
      }));
    }),
  ),
  // 19
  http.post("*/api/buyer/shops/:shopId/order-lookup", ({ params, request }) =>
    guard(async () => {
      const b = await body<OrderLookupRequest>(request, "order_lookup_request");
      await latency("api");
      return json(transact((s, c) => lookupOrder(s, c, String(params.shopId), b.order_code)));
    }),
  ),
  // 20
  http.post("*/api/buyer/shops/:shopId/requests", ({ params, request }) =>
    guard(async () => {
      const b = await body<BuyerRequestCreate>(request, "buyer_request_create");
      await latency("api");
      const out = transact((s, c) => createRequest(s, c, String(params.shopId), b));
      setBuyerCookie({ request_id: out.requestId, dev: out.dev });
      return json(out.created, 201);
    }),
  ),
  // 21
  http.get("*/api/buyer/session", () =>
    guard(async () => {
      const c = buyer();
      await latency("api");
      return json(transact((s, ctx) => getSession(s, ctx, c.request_id, c.dev)));
    }),
  ),
  // 22
  http.post("*/api/buyer/session/handoff", () =>
    guard(async () => {
      const c = buyer();
      await latency("api");
      return json(transact((s, ctx) => createHandoff(s, ctx, c.request_id, c.dev)), 201);
    }),
  ),
  // 23
  http.post("*/api/buyer/handoff/redeem", ({ request }) =>
    guard(async () => {
      const b = await body<HandoffRedeemRequest>(request, "handoff_redeem_request");
      await latency("api");
      const out = transact((s, ctx) => redeemHandoff(s, ctx, b.token));
      setBuyerCookie(out.cookie);
      return json(out.session);
    }),
  ),
  // 24
  http.post("*/api/buyer/session/beats/next", ({ request }) =>
    guard(async () => {
      const c = buyer();
      const b = await body<NextBeatRequest>(request, "next_beat_request");
      await latency("api");
      return json(transact((s, ctx) => nextBeat(s, ctx, c.request_id, c.dev, b)));
    }),
  ),
  // 25
  http.post("*/api/buyer/session/beats/:index/upload-urls", ({ params }) =>
    guard(async () => {
      const c = buyer();
      await latency("api");
      return json(transact((s, ctx) => uploadUrls(s, ctx, c.request_id, c.dev, Number(params.index))));
    }),
  ),
  // 26
  http.post("*/api/buyer/session/beats/:index/complete", ({ params, request }) =>
    guard(async () => {
      const c = buyer();
      const b = await body<BeatCompleteRequest>(request, "beat_complete_request");
      // Lateness is judged when the call arrives; the simulated AI check runs after.
      const result = transact((s, ctx) => completeBeat(s, ctx, c.request_id, c.dev, Number(params.index), b));
      if (result.outcome !== "late") await latency("check");
      return json(result);
    }),
  ),
  // 27
  http.delete("*/api/buyer/session/frames", () =>
    guard(async () => {
      const c = buyer();
      const keys = transact((s) => {
        const prefix = `frames/`;
        const own = Object.keys(s.uploads).filter((k) => k.startsWith(prefix) && k.includes(`/${c.request_id}/`));
        for (const k of own) delete s.uploads[k];
        const req = s.requests[c.request_id];
        if (req) req.frames_deleted = true;
        return own;
      });
      if (blobStore) await Promise.all(keys.map((k) => del(k, blobStore)));
      return new HttpResponse(null, { status: 204 });
    }),
  ),
  // Presigned GET stand-in: serves uploaded frames and reference photos back to the page.
  http.get("*/__mock-s3/:key", async ({ request }) => {
    const key = parseUploadUrl(`${request.url}${request.url.includes("?") ? "" : "?exp=0"}`)?.key;
    const stored = key && blobStore ? await get<ArrayBuffer | Blob>(key, blobStore).catch(() => undefined) : undefined;
    if (!stored) return new HttpResponse(null, { status: 404 });
    const blob = stored instanceof Blob ? stored : new Blob([stored], { type: "image/jpeg" });
    return new HttpResponse(blob, { headers: { "Content-Type": "image/jpeg" } });
  }),
  // Presigned PUT stand-in (S3).
  http.put("*/__mock-s3/:key", ({ request }) =>
    guard(async () => {
      const parsed = parseUploadUrl(request.url);
      if (!parsed) return new HttpResponse(null, { status: 400 });
      if (request.headers.get("content-type") !== "image/jpeg") return new HttpResponse(null, { status: 403 });
      // ArrayBuffer, not Blob: WebKit's IndexedDB often fails to store Blobs ("Error preparing Blob/File data").
      const bytes = await request.arrayBuffer();
      const ok = transact((s, ctx) => recordUpload(s, ctx, request.url, bytes.byteLength));
      if (!ok) return new HttpResponse("Request has expired", { status: 403 });
      if (blobStore) await saveFrame(parsed.key, bytes);
      return new HttpResponse(null, { status: 200 });
    }),
  ),
];
