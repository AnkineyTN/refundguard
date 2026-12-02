import { createContext, useContext } from "react";
import type { AssistantChat } from "./useAssistantChat";

export const AssistantContext = createContext<AssistantChat | null>(null);

export function useAssistant(): AssistantChat {
  const chat = useContext(AssistantContext);
  if (!chat) throw new Error("useAssistant needs an AssistantProvider");
  return chat;
}
