export const qk = {
  config: ["public", "config"] as const,
  demo: ["public", "demo"] as const,
  shop: (slug: string) => ["public", "shop", slug] as const,
  shopProducts: (slug: string, q: string) => ["public", "shop", slug, "products", q] as const,
  buyerRequest: (code: string) => ["buyer", "request", code] as const,
  sellerMe: ["seller", "me"] as const,
  sellerStats: ["seller", "stats"] as const,
  sellerRequests: (status?: string) => ["seller", "requests", status ?? "all"] as const,
  sellerRequest: (id: string) => ["seller", "request", id] as const,
  sellerProducts: ["seller", "products"] as const,
  batchAlerts: (status?: string) => ["seller", "batch-alerts", status ?? "all"] as const,
};
