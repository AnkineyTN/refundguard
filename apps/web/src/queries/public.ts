import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "@/api/client";
import { qk } from "./keys";

export const usePublicConfig = () =>
  useQuery({ queryKey: qk.config, queryFn: () => unwrap(api.GET("/api/public/config")), staleTime: Infinity });

export const usePublicDemo = () => useQuery({ queryKey: qk.demo, queryFn: () => unwrap(api.GET("/api/public/demo")) });

export const useShop = (shopSlug: string) =>
  useQuery({
    queryKey: qk.shop(shopSlug),
    queryFn: () => unwrap(api.GET("/api/public/shops/{shopSlug}", { params: { path: { shopSlug } } })),
  });

export const useShopProducts = (shopSlug: string, q: string) =>
  useQuery({
    queryKey: qk.shopProducts(shopSlug, q),
    queryFn: () =>
      unwrap(api.GET("/api/public/shops/{shopSlug}/products", { params: { path: { shopSlug }, query: q ? { q } : {} } })),
    placeholderData: (prev) => prev,
  });
