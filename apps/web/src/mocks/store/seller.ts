import type { S } from "@/api/client";
import type { Ctx } from "./buyer";
import { tick } from "./buyer";
import { between, randomId } from "./rng";
import { LIMITS, MockError, type MockState, type ProductRec, type RequestRec } from "./state";

const iso = (ms: number) => new Date(ms).toISOString();
const PAGE = 20;
const STATUSES: S<"RequestStatus">[] = [
  "draft",
  "capturing",
  "analyzing",
  "analysis_failed",
  "awaiting_review",
  "reshoot_requested",
  "accepted",
  "rejected",
];

/** Image URLs are opaque to rules; handlers resolve `idb:<id>` to blob URLs (fresh on every GET, G15). */
export type UrlResolver = (stored: string) => string;

function sellerId(s: MockState): string {
  if (!s.session.sellerId) throw new MockError(401, "UNAUTHENTICATED", "Chưa đăng nhập.");
  return s.session.sellerId;
}

function session(s: MockState, id: string): S<"SellerSession"> {
  const seller = s.sellers.find((x) => x.id === id)!;
  return { sellerId: seller.id, shopName: seller.shopName };
}

export function login(s: MockState, body: S<"SellerLoginBody">): S<"SellerSession"> {
  const seller = s.sellers.find((x) => x.email === body.email.trim().toLowerCase() && x.password === body.password);
  if (!seller) throw new MockError(401, "UNAUTHENTICATED", "Sai email hoặc mật khẩu.");
  s.session.sellerId = seller.id;
  return session(s, seller.id);
}

export function demoLogin(s: MockState): S<"SellerSession"> {
  s.session.sellerId = s.sellers[0]!.id;
  return session(s, s.session.sellerId);
}

export function logout(s: MockState): void {
  s.session.sellerId = null;
}

export function me(s: MockState, ctx: Ctx): S<"SellerMe"> {
  const seller = s.sellers.find((x) => x.id === sellerId(s))!;
  return { sellerId: seller.id, shopName: seller.shopName, shopSlug: seller.shopSlug, shopUrl: `${ctx.origin}/s/${seller.shopSlug}` };
}

export function stats(s: MockState, ctx: Ctx): S<"SellerStats"> {
  tick(s, ctx.now, ctx.rng);
  const id = sellerId(s);
  const byStatus = Object.fromEntries(STATUSES.map((st) => [st, 0])) as S<"SellerStats">["byStatus"];
  for (const r of s.requests) if (r.sellerId === id) byStatus[r.status] += 1;
  return { byStatus, openBatchAlerts: s.batchAlerts.filter((a) => a.sellerId === id && a.status === "new").length };
}

// ---------- products ----------

function productView(p: ProductRec, url: UrlResolver): S<"SellerProduct"> {
  return {
    id: p.id,
    sku: p.sku,
    name: p.name,
    description: p.description,
    isActive: p.isActive,
    referenceSource: p.referenceSource,
    images: p.images.map((i) => ({ id: i.id, url: url(i.url) })),
  };
}

function ownProduct(s: MockState, id: string): ProductRec {
  const p = s.products.find((x) => x.id === id && x.sellerId === sellerId(s));
  if (!p) throw new MockError(404, "NOT_FOUND", "Không tìm thấy sản phẩm.");
  return p;
}

export function listProducts(s: MockState, url: UrlResolver): S<"SellerProduct">[] {
  const id = sellerId(s);
  return s.products.filter((p) => p.sellerId === id).map((p) => productView(p, url));
}

function checkSku(s: MockState, sid: string, sku: string, exceptId?: string): string {
  const v = sku.trim().toUpperCase();
  if (!v) throw new MockError(400, "VALIDATION_FAILED", "Thiếu SKU.", { fields: { sku: "required" } });
  if (s.products.some((p) => p.sellerId === sid && p.sku === v && p.id !== exceptId)) {
    throw new MockError(409, "ALREADY_EXISTS", "SKU đã tồn tại.", { field: "sku" });
  }
  return v;
}

export function createProduct(s: MockState, body: S<"CreateProductBody">, ctx: Ctx, url: UrlResolver): S<"SellerProduct"> {
  const sid = sellerId(s);
  if (!body.name?.trim()) throw new MockError(400, "VALIDATION_FAILED", "Thiếu tên.", { fields: { name: "required" } });
  const p: ProductRec = {
    id: randomId(ctx.rng, "prod"),
    sellerId: sid,
    sku: checkSku(s, sid, body.sku),
    name: body.name.trim(),
    description: body.description ?? "",
    isActive: body.isActive,
    referenceSource: null,
    images: [],
  };
  s.products.push(p);
  return productView(p, url);
}

export function patchProduct(s: MockState, id: string, body: S<"PatchProductBody">, url: UrlResolver): S<"SellerProduct"> {
  const p = ownProduct(s, id);
  if (body.sku !== undefined) p.sku = checkSku(s, p.sellerId, body.sku, p.id);
  if (body.name !== undefined) p.name = body.name.trim();
  if (body.description !== undefined) p.description = body.description;
  if (body.isActive !== undefined) p.isActive = body.isActive;
  return productView(p, url);
}

export function addReferenceImage(
  s: MockState,
  productId: string,
  image: { type: string; size: number },
  ctx: Ctx,
  url: UrlResolver,
): { image: S<"ProductImage">; imageId: string } {
  const p = ownProduct(s, productId);
  if (image.type !== "image/jpeg") throw new MockError(415, "UNSUPPORTED_MEDIA", "Chỉ nhận ảnh JPEG.");
  if (image.size > LIMITS.maxReferenceBytes) throw new MockError(413, "PAYLOAD_TOO_LARGE", "Ảnh vượt 5 MB.");
  const imageId = randomId(ctx.rng, "img");
  if (p.images.length === 0) p.referenceSource = s.requests.some((r) => r.productId === p.id) ? "post_claim" : "pre_upload";
  p.images.push({ id: imageId, url: `idb:${imageId}` });
  return { image: { id: imageId, url: url(`idb:${imageId}`) }, imageId };
}

export function deleteReferenceImage(s: MockState, productId: string, imageId: string): void {
  const p = ownProduct(s, productId);
  const before = p.images.length;
  p.images = p.images.filter((i) => i.id !== imageId);
  if (p.images.length === before) throw new MockError(404, "NOT_FOUND", "Không tìm thấy ảnh.");
}

// ---------- requests ----------

function ownRequestById(s: MockState, id: string): RequestRec {
  const r = s.requests.find((x) => x.id === id);
  if (!r) throw new MockError(404, "NOT_FOUND", "Không tìm thấy hồ sơ.");
  if (r.sellerId !== sellerId(s)) throw new MockError(403, "FORBIDDEN", "Không có quyền.");
  return r;
}

function verdictOf(s: MockState, r: RequestRec) {
  return s.verdicts.find((v) => v.id === r.verdictId)?.payload ?? null;
}

function alertOf(s: MockState, r: RequestRec) {
  return s.batchAlerts.find((a) => a.requestIds.includes(r.id) && a.status !== "dismissed") ?? null;
}

export function batchAlertView(s: MockState, a: MockState["batchAlerts"][number]): S<"BatchAlert"> {
  const p = s.products.find((x) => x.id === a.productId)!;
  return {
    id: a.id,
    product: { sku: p.sku, name: p.name },
    defectType: a.defectType,
    requestCount: a.requestIds.length,
    requestCodes: a.requestIds.map((id) => s.requests.find((r) => r.id === id)?.code ?? id),
    windowStart: iso(a.windowStart),
    status: a.status,
  };
}

export function listRequests(s: MockState, query: { status?: string | null; cursor?: string | null }, ctx: Ctx): S<"SellerRequestList"> {
  tick(s, ctx.now, ctx.rng);
  const id = sellerId(s);
  const all = s.requests
    .filter((r) => r.sellerId === id && (!query.status || r.status === query.status))
    .sort((a, b) => b.createdAt - a.createdAt);
  const start = query.cursor ? all.findIndex((r) => r.id === query.cursor) + 1 : 0;
  const page = all.slice(start, start + PAGE);
  return {
    items: page.map((r) => {
      const p = s.products.find((x) => x.id === r.productId)!;
      const v = verdictOf(s, r);
      return {
        id: r.id,
        code: r.code,
        createdAt: iso(r.createdAt),
        status: r.status,
        product: { sku: p.sku, name: p.name },
        reason: r.reason,
        score: v?.score ?? null,
        label: v?.label ?? null,
        orderCode: r.orderCode,
        flags: {
          batchAlertId: alertOf(s, r)?.id ?? null,
          hardRules: v?.hard_rules.map((h) => h.code) ?? [],
          lowConfidence: v?.low_confidence ?? false,
        },
      };
    }),
    nextCursor: start + PAGE < all.length ? (page.at(-1)?.id ?? null) : null,
  };
}

export function requestDetail(s: MockState, id: string, ctx: Ctx, url: UrlResolver): S<"SellerRequestDetail"> {
  tick(s, ctx.now, ctx.rng);
  const r = ownRequestById(s, id);
  const p = s.products.find((x) => x.id === r.productId)!;
  const alert = alertOf(s, r);
  return {
    id: r.id,
    code: r.code,
    createdAt: iso(r.createdAt),
    status: r.status,
    buyerEmail: r.email,
    orderCode: r.orderCode,
    buyerInputVerified: false,
    product: {
      sku: p.sku,
      name: p.name,
      description: p.description,
      referenceImages: p.images.map((i) => ({ url: url(i.url) })),
      referenceSource: p.referenceSource,
    },
    reason: r.reason,
    description: r.description,
    challenges: s.challenges
      .filter((c) => c.requestId === r.id)
      .sort((a, b) => a.attemptNo - b.attemptNo)
      .map((c) => ({
        attemptNo: c.attemptNo,
        status: c.status,
        steps: s.steps
          .filter((x) => x.challengeId === c.id)
          .sort((a, b) => a.index - b.index)
          .map((st) => ({
            index: st.index,
            kind: st.kind,
            status: st.status,
            frames: s.frames
              .filter((f) => f.stepId === st.id)
              .map((f) => ({
                frameId: f.id,
                attemptNo: f.attemptNo,
                url: f.hasImage ? url(`idb:${f.id}`) : (f.staticUrl ?? null),
                outcome: f.outcome,
                params: f.params,
                issuedAt: iso(f.issuedAt),
                receivedAt: iso(f.receivedAt),
              })),
          })),
      })),
    verdict: verdictOf(s, r),
    batchAlert: alert ? batchAlertView(s, alert) : null,
    canReshoot: r.status === "awaiting_review" && r.challengeCount < LIMITS.maxChallenges,
  };
}

export function decide(s: MockState, id: string, body: S<"DecisionBody">, ctx: Ctx): S<"RequestStatusResponse"> {
  tick(s, ctx.now, ctx.rng);
  const r = ownRequestById(s, id);
  if (body.decision === "reshoot") {
    if (r.status !== "awaiting_review") throw new MockError(409, "INVALID_STATE", "Chỉ yêu cầu chụp lại khi đang chờ duyệt.");
    if (r.challengeCount >= LIMITS.maxChallenges) throw new MockError(409, "NO_ATTEMPTS_LEFT", "Người mua đã hết lượt chụp.");
    r.status = "reshoot_requested";
  } else {
    if (r.status !== "awaiting_review" && r.status !== "analysis_failed") {
      throw new MockError(409, "INVALID_STATE", "Hồ sơ không ở trạng thái chờ duyệt.");
    }
    r.status = body.decision === "accept" ? "accepted" : "rejected";
  }
  r.decision = body.decision;
  r.sellerMessage = body.messageToBuyer.trim() || null;
  return { status: r.status };
}

export function retryAnalysis(s: MockState, id: string, ctx: Ctx): S<"RequestStatusResponse"> {
  tick(s, ctx.now, ctx.rng);
  const r = ownRequestById(s, id);
  if (r.status !== "analysis_failed") throw new MockError(409, "INVALID_STATE", "Chỉ phân tích lại khi phân tích lỗi.");
  r.status = "analyzing";
  r.scenarioAtSubmit = "all_pass"; // the retry succeeds
  r.verdictReadyAt = ctx.now + between(ctx.rng, s.settings.verdictLatencyMs);
  return { status: "analyzing" };
}

export function listBatchAlerts(s: MockState, status: string | null): S<"BatchAlert">[] {
  const id = sellerId(s);
  return s.batchAlerts.filter((a) => a.sellerId === id && (!status || a.status === status)).map((a) => batchAlertView(s, a));
}

export function patchBatchAlert(s: MockState, alertId: string, body: S<"PatchBatchAlertBody">): S<"BatchAlert"> {
  const a = s.batchAlerts.find((x) => x.id === alertId && x.sellerId === sellerId(s));
  if (!a) throw new MockError(404, "NOT_FOUND", "Không tìm thấy cảnh báo.");
  if (body.status !== "confirmed" && body.status !== "dismissed") throw new MockError(400, "VALIDATION_FAILED", "Trạng thái không hợp lệ.");
  a.status = body.status;
  return batchAlertView(s, a);
}
