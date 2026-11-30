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
  applyUrlFlags(location.search);
  const worker = setupWorker(...handlersFor(groups));
  await worker.start({
    onUnhandledFrame: "bypass",
    quiet: import.meta.env.PROD,
    serviceWorker: { url: "/mockServiceWorker.js" },
  });
  reloadIfUncontrolled();
  return true;
}

const RELOAD_FLAG = "tk-msw-reloaded";

/**
 * Without a controlling service worker (hard reload, Safari restarting the worker), requests skip the mock and
 * reach the static host, which answers 404. Reload once to let the worker take control; the flag stops a loop.
 */
function reloadIfUncontrolled(): void {
  try {
    if (navigator.serviceWorker?.controller) {
      sessionStorage.removeItem(RELOAD_FLAG);
      return;
    }
    if (sessionStorage.getItem(RELOAD_FLAG)) return;
    sessionStorage.setItem(RELOAD_FLAG, "1");
    location.reload();
  } catch {
    /* storage blocked: keep running without the guard */
  }
}
