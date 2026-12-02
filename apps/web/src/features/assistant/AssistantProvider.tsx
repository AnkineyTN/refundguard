import type { ReactNode } from "react";
import { AssistantContext } from "./context";
import { useAssistantChat } from "./useAssistantChat";

/**
 * Holds the conversation of the assistant in memory for the whole seller console, so it survives a move between the
 * request pages and the other tabs. Signing out or reloading drops it, as the contract says.
 */
export function AssistantProvider({ children }: { children: ReactNode }) {
  const chat = useAssistantChat();
  return <AssistantContext value={chat}>{children}</AssistantContext>;
}
