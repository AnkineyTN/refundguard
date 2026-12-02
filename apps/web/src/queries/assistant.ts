import type { AssistantRequest } from "@refundguard/contracts/types";
import { useMutation } from "@tanstack/react-query";
import { api } from "@/api/http";

/**
 * Endpoint 32. One question can take about 25 s on the server, and the web app sets no timeout of its own (the API
 * answers a fixed sentence at 24 s). `signal` only cancels the call when the chat goes away.
 */
export function useAskAssistant() {
  return useMutation({
    mutationFn: ({ body, signal }: { body: AssistantRequest; signal?: AbortSignal }) => api("seller.assistant", { body, signal }),
    retry: false,
  });
}
