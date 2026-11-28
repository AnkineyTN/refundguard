import { mockedGroups } from "@/api/mode";

/** Starts MSW (dev and production builds) for every group not listed in VITE_API_REAL. */
export async function enableMocking(): Promise<boolean> {
  const groups = mockedGroups();
  if (groups.length === 0) return false;
  const [{ setupWorker }, { handlersFor }, { applyUrlFlags }] = await Promise.all([
    import("msw/browser"),
    import("./handlers"),
    import("./store"),
  ]);
  await applyUrlFlags(location.search);
  const worker = setupWorker(...handlersFor(groups));
  await worker.start({
    onUnhandledFrame: "bypass",
    quiet: import.meta.env.PROD,
    serviceWorker: { url: "/mockServiceWorker.js" },
  });
  return true;
}
