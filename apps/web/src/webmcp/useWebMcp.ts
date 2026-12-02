import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { useNavigate } from "react-router";
import { cancelPendingConfirm, isConfirmPending, requestConfirm } from "./confirm";
import { injectOriginTrial } from "./originTrial";
import { createTools } from "./tools";

const warn = (name: string, e: unknown) => console.warn(`[webmcp] could not register ${name}:`, e);

/**
 * Registers the 8 seller tools with the browser's agent (docs/17-ui-webmcp.md). Call it where the seller is signed in
 * (SellerLayout), with `enabled` true only once the profile is loaded. A browser without WebMCP: nothing happens and
 * the page works as before. Sign-out or leaving /seller/* runs the cleanup: `abort()` removes the tools (there is no
 * unregisterTool) and an open dialog counts as "Hủy".
 */
export function useWebMcp(enabled: boolean): void {
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  useEffect(() => {
    if (!enabled) return;
    injectOriginTrial(import.meta.env.VITE_WEBMCP_OT_TOKEN as string | undefined); // before the support check
    if (!("modelContext" in document) || !document.modelContext) {
      if (import.meta.env.DEV) console.info("[webmcp] document.modelContext is missing: flag off, Chrome older than 149, or no origin trial token.");
      return;
    }
    const modelContext = document.modelContext;

    const ac = new AbortController();
    for (const tool of createTools({ navigate, queryClient, confirm: requestConfirm, signal: ac.signal, isConfirmPending })) {
      try {
        // A tool that fails to register must not stop the others or the page.
        void Promise.resolve(modelContext.registerTool(tool, { signal: ac.signal })).catch((e: unknown) => warn(tool.name, e));
      } catch (e) {
        warn(tool.name, e);
      }
    }
    return () => {
      ac.abort();
      cancelPendingConfirm();
    };
  }, [enabled, navigate, queryClient]);
}
