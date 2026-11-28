import { DEMO_SCENARIOS } from "../demoScenarios";
import { getState, run } from "../store";
import { LIMITS, MockError } from "../store/state";
import { guard, http, normalizeVi } from "./common";

export const publicHandlers = [
  http.get("/api/health", ({ response }) => response(200).json({ status: "ok" })),
  http.get("/api/public/config", ({ response }) =>
    response(200).json({ demoMode: true, maxUploadBytes: LIMITS.maxUploadBytes }),
  ),
  http.get("/api/public/shops/{shopSlug}", ({ params, response }) =>
    guard(response, () => {
      const seller = getState().sellers.find((x) => x.shopSlug === params.shopSlug);
      if (!seller) throw new MockError(404, "NOT_FOUND", "Không tìm thấy shop.");
      return response(200).json({ shopName: seller.shopName, shopSlug: seller.shopSlug });
    }),
  ),
  http.get("/api/public/shops/{shopSlug}/products", ({ params, query, response }) =>
    guard(response, () => {
      const s = getState();
      const seller = s.sellers.find((x) => x.shopSlug === params.shopSlug);
      if (!seller) throw new MockError(404, "NOT_FOUND", "Không tìm thấy shop.");
      const q = normalizeVi(query.get("q") ?? "");
      const items = s.products
        .filter((p) => p.sellerId === seller.id && p.isActive)
        .filter((p) => !q || normalizeVi(`${p.sku} ${p.name}`).includes(q))
        .map((p) => ({
          productId: p.id,
          sku: p.sku,
          name: p.name,
          thumbnailUrl: p.images[0]?.url.startsWith("/") ? p.images[0].url : null,
        }));
      return response(200).json(items);
    }),
  ),
  http.get("/api/public/demo", ({ response }) => {
    const s = run((st) => st); // touch so a first visit persists the seed
    const seller = s.sellers[0]!;
    return response(200).json({
      shopName: seller.shopName,
      shopSlug: seller.shopSlug,
      shopUrl: `${location.origin}/s/${seller.shopSlug}`,
      seller: { email: seller.email, password: seller.password },
      suggestedOrderCodes: ["DEMO-001", "DEMO-002", "DEMO-003"],
      scenarios: DEMO_SCENARIOS,
    });
  }),
];
