import type { AssistantHistoryItem } from "@refundguard/contracts/types";

/** Limits of AssistantRequest (contracts/assistant.schema.json). */
export const MESSAGE_MAX = 500;
export const HISTORY_MAX_TURNS = 10;
export const HISTORY_TEXT_MAX = 2100;

/**
 * The `history` of the next question: the last 10 turns, oldest first, each text cut to 2100 characters.
 * `turns` holds only what the server accepted: the seller's question and the `answer_vi` of every 200 reply (the two
 * fixed sentences included). A question that failed (429, 502, 503, network) is never added, so it is never here.
 */
export function buildHistory(turns: readonly AssistantHistoryItem[]): AssistantHistoryItem[] {
  return turns.slice(-HISTORY_MAX_TURNS).map((t) => ({ role: t.role, text: t.text.slice(0, HISTORY_TEXT_MAX) }));
}

/** The message to send: trimmed; null when it is empty or longer than 500 characters. */
export function messageToSend(raw: string): string | null {
  const text = raw.trim();
  return text.length === 0 || text.length > MESSAGE_MAX ? null : text;
}
