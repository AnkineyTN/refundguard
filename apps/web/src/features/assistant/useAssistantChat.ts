import type { AssistantHistoryItem, AssistantReply } from "@refundguard/contracts/types";
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "@/api/errors";
import { cancelSpeech } from "@/lib/speech";
import { useAskAssistant } from "@/queries/assistant";
import { sellerKeys } from "@/queries/seller";
import { buildHistory, messageToSend } from "./history";

/** One bubble of the conversation: the seller's question, or an answer with what the assistant did. */
export type ChatMessage = { id: number; role: "user"; text: string } | { id: number; role: "assistant"; text: string; reply: AssistantReply };

/** Why the last question failed, which decides the buttons the chat offers. */
export interface ChatError {
  kind: "rate_limited" | "daily_cap" | "unavailable" | "network" | "invalid" | "unauthenticated";
  message: string;
}

export const NETWORK_VI = "Không kết nối được, bạn thử lại.";

/** Server answers → what the chat does (docs/13-ui-assistant.md §4). */
export function chatErrorOf(e: unknown): ChatError {
  if (e instanceof ApiError) {
    switch (e.code) {
      case "rate_limited":
        return { kind: "rate_limited", message: e.messageVi };
      case "daily_cap_reached":
        return { kind: "daily_cap", message: e.messageVi };
      case "ai_unavailable":
        return { kind: "unavailable", message: e.messageVi };
      case "unauthenticated":
        return { kind: "unauthenticated", message: e.messageVi };
      case "validation_failed":
        return { kind: "invalid", message: e.messageVi };
      default:
        // Status 0 (no network) and an answer without the error envelope (the gateway cut it at 29 s) read the same.
        return { kind: "network", message: NETWORK_VI };
    }
  }
  return { kind: "network", message: NETWORK_VI };
}

export interface AssistantChat {
  messages: ChatMessage[];
  /** The question being answered; its bubble shows while the server works. */
  pending: string | null;
  draft: string;
  setDraft: (text: string) => void;
  error: ChatError | null;
  /** 429: the seller asked all the questions of the day; the input stays locked until the page is loaded again. */
  locked: boolean;
  /** `messages_left_today` of the last 200 reply; null before the first one. */
  left: number | null;
  send: (text?: string) => Promise<void>;
  /** Read each new answer aloud. Off at the start; kept in memory like the rest of the chat. */
  readAloud: boolean;
  setReadAloud: (on: boolean) => void;
}

/**
 * The chat of the seller's assistant. Everything lives in memory: no localStorage, no URL (a reply can hold a buyer's
 * complaint). `turns` is the `history` source and gets a question only with its 200 answer.
 */
export function useAssistantChat(): AssistantChat {
  const ask = useAskAssistant();
  const qc = useQueryClient();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [pending, setPending] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<ChatError | null>(null);
  const [locked, setLocked] = useState(false);
  const [left, setLeft] = useState<number | null>(null);
  const [readAloud, setReadAloudState] = useState(false);
  const turns = useRef<AssistantHistoryItem[]>([]);
  const nextId = useRef(1);
  const busy = useRef(false);
  const controller = useRef<AbortController | null>(null);

  useEffect(() => () => controller.current?.abort(), []);

  const send = useCallback(
    async (text?: string) => {
      const message = messageToSend(text ?? draft);
      if (message === null || busy.current || locked) return;
      busy.current = true;
      cancelSpeech(); // a new question: the old answer stops
      setError(null);
      setPending(message);
      controller.current = new AbortController();
      try {
        const reply = await ask.mutateAsync({ body: { message, history: buildHistory(turns.current) }, signal: controller.current.signal });
        turns.current = [...turns.current, { role: "user", text: message }, { role: "assistant", text: reply.answer_vi }];
        setMessages((cur) => [
          ...cur,
          { id: nextId.current++, role: "user", text: message },
          { id: nextId.current++, role: "assistant", text: reply.answer_vi, reply },
        ]);
        setLeft(reply.messages_left_today);
        setDraft("");
      } catch (e) {
        if (e instanceof DOMException && e.name === "AbortError") return;
        const failure = chatErrorOf(e);
        setError(failure);
        if (failure.kind === "rate_limited") setLocked(true);
        if (failure.kind === "unauthenticated") void qc.invalidateQueries({ queryKey: sellerKeys.me });
      } finally {
        busy.current = false;
        setPending(null);
      }
    },
    [ask, draft, locked, qc],
  );

  const setReadAloud = useCallback((on: boolean) => {
    if (!on) cancelSpeech();
    setReadAloudState(on);
  }, []);

  return { messages, pending, draft, setDraft, error, locked, left, send, readAloud, setReadAloud };
}
