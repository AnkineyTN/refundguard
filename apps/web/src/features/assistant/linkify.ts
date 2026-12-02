/** A piece of an answer: plain text, or a request id the answer cites. */
export type AnswerPart = { kind: "text"; text: string } | { kind: "request"; text: string; id: string };

const escapeRegExp = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/**
 * Splits `answer_vi` into text and cited request ids. Only an id that the server put in `cited_request_ids` becomes a
 * link, and only when it appears whole; any other text, including `<script>` or markup, stays plain text. The parts are
 * rendered as React text nodes: nothing here is ever parsed as HTML or Markdown.
 */
export function splitAnswer(answer: string, citedIds: readonly string[]): AnswerPart[] {
  const ids = [...new Set(citedIds)].filter(Boolean);
  if (ids.length === 0) return [{ kind: "text", text: answer }];
  // Longest first, so an id never loses to a shorter one it contains; not preceded or followed by an id character.
  const alternatives = ids.sort((a, b) => b.length - a.length).map(escapeRegExp).join("|");
  const re = new RegExp(`(?<![0-9A-Za-z])(${alternatives})(?![0-9A-Za-z])`, "g");
  const parts: AnswerPart[] = [];
  let last = 0;
  for (const m of answer.matchAll(re)) {
    const at = m.index ?? 0;
    if (at > last) parts.push({ kind: "text", text: answer.slice(last, at) });
    parts.push({ kind: "request", text: m[1]!, id: m[1]! });
    last = at + m[1]!.length;
  }
  if (last < answer.length) parts.push({ kind: "text", text: answer.slice(last) });
  return parts.length > 0 ? parts : [{ kind: "text", text: answer }];
}

/** The short form of a request id on a chip: its last 8 characters. */
export const shortId = (id: string): string => id.slice(-8);
