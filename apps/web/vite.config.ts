import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

/** Default real groups per mode; an explicit VITE_API_REAL env var wins (e.g. VITE_API_REAL=buyer pnpm build:mock). */
const REAL_GROUPS_BY_MODE: Record<string, string> = { real: "public,buyer,seller", mock: "", development: "", test: "" };

export default defineConfig(({ mode }) => {
  process.env.VITE_API_REAL ??= REAL_GROUPS_BY_MODE[mode] ?? "";
  return config;
});

const config = {
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  // Quick tunnels (cloudflared) for phone tests until staging exists: both the dev server and `vite preview` accept them.
  server: { proxy: { "/api": "http://localhost:3000" }, allowedHosts: [".trycloudflare.com"] },
  preview: { allowedHosts: [".trycloudflare.com"] },
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
  },
};
