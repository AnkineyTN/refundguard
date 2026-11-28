import { get, set } from "idb-keyval";
import { HttpResponse } from "msw";
import { blobStore, run } from "../store";
import {
  addReferenceImage,
  createProduct,
  decide,
  deleteReferenceImage,
  demoLogin,
  listBatchAlerts,
  listProducts,
  listRequests,
  login,
  logout,
  me,
  patchBatchAlert,
  patchProduct,
  requestDetail,
  retryAnalysis,
  stats,
} from "../store/seller";
import { guard, http } from "./common";

const MISSING = "/mock-assets/frame-missing.svg";
const objectUrls = new Map<string, string>();

/** Replaces every "idb:<id>" string with an object URL for the Blob stored in IndexedDB. */
async function resolveIdb<T>(value: T): Promise<T> {
  const ids = new Set<string>();
  const walk = (v: unknown): void => {
    if (typeof v === "string" && v.startsWith("idb:")) ids.add(v.slice(4));
    else if (Array.isArray(v)) v.forEach(walk);
    else if (v && typeof v === "object") Object.values(v).forEach(walk);
  };
  walk(value);
  for (const id of ids) {
    if (objectUrls.has(id)) continue;
    const blob = blobStore ? await get<Blob>(id, blobStore) : undefined;
    if (blob) objectUrls.set(id, URL.createObjectURL(blob));
  }
  return JSON.parse(JSON.stringify(value), (_k, v: unknown) =>
    typeof v === "string" && v.startsWith("idb:") ? (objectUrls.get(v.slice(4)) ?? MISSING) : v,
  ) as T;
}

const keep = (u: string) => u;

export const sellerHandlers = [
  http.post("/api/seller/auth/login", async ({ request, response }) => {
    const body = await request.json();
    return guard(response, () => response(200).json(run((s) => login(s, body))));
  }),
  http.post("/api/seller/auth/demo-login", ({ response }) => response(200).json(run((s) => demoLogin(s)))),
  http.post("/api/seller/auth/logout", ({ response }) => {
    run((s) => logout(s));
    return response(204).empty();
  }),
  http.get("/api/seller/me", ({ response }) => guard(response, () => response(200).json(run((s, c) => me(s, c))))),
  http.get("/api/seller/stats", ({ response }) => guard(response, () => response(200).json(run((s, c) => stats(s, c))))),
  http.get("/api/seller/shop/qr.png", ({ response }) =>
    response.untyped(HttpResponse.json({ error: { code: "NOT_FOUND", message: "Mock: dùng QR dựng sẵn trên web.", details: {} } }, { status: 404 })),
  ),
  http.get("/api/seller/products", ({ response }) =>
    guard(response, async () => response(200).json(await resolveIdb(run((s) => listProducts(s, keep))))),
  ),
  http.post("/api/seller/products", async ({ request, response }) => {
    const body = await request.json();
    return guard(response, () => response(201).json(run((s, c) => createProduct(s, body, c, keep))));
  }),
  http.patch("/api/seller/products/{productId}", async ({ params, request, response }) => {
    const body = await request.json();
    return guard(response, async () => response(200).json(await resolveIdb(run((s) => patchProduct(s, params.productId, body, keep)))));
  }),
  http.post("/api/seller/products/{productId}/images", async ({ params, request, response }) => {
    const form = await request.formData().catch(() => null);
    const image = form?.get("image");
    return guard(response, async () => {
      const blob = image instanceof Blob ? image : new Blob();
      const { image: view, imageId } = run((s, c) => addReferenceImage(s, params.productId, { type: blob.type, size: blob.size }, c, keep));
      if (blobStore) await set(imageId, blob, blobStore);
      return response(201).json(await resolveIdb(view));
    });
  }),
  http.delete("/api/seller/products/{productId}/images/{imageId}", ({ params, response }) =>
    guard(response, () => {
      run((s) => deleteReferenceImage(s, params.productId, params.imageId));
      return response(204).empty();
    }),
  ),
  http.get("/api/seller/requests", ({ query, response }) =>
    guard(response, () =>
      response(200).json(run((s, c) => listRequests(s, { status: query.get("status"), cursor: query.get("cursor") }, c))),
    ),
  ),
  http.get("/api/seller/requests/{requestId}", ({ params, response }) =>
    guard(response, async () => response(200).json(await resolveIdb(run((s, c) => requestDetail(s, params.requestId, c, keep))))),
  ),
  http.post("/api/seller/requests/{requestId}/decision", async ({ params, request, response }) => {
    const body = await request.json();
    return guard(response, () => response(200).json(run((s, c) => decide(s, params.requestId, body, c))));
  }),
  http.post("/api/seller/requests/{requestId}/retry-analysis", ({ params, response }) =>
    guard(response, () => response(200).json(run((s, c) => retryAnalysis(s, params.requestId, c)))),
  ),
  http.get("/api/seller/batch-alerts", ({ query, response }) =>
    guard(response, () => response(200).json(run((s) => listBatchAlerts(s, query.get("status"))))),
  ),
  http.patch("/api/seller/batch-alerts/{alertId}", async ({ params, request, response }) => {
    const body = await request.json();
    return guard(response, () => response(200).json(run((s) => patchBatchAlert(s, params.alertId, body))));
  }),
];
