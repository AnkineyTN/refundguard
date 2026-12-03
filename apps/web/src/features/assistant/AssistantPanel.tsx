import { Bot, Loader2, Mic, SendHorizontal, Square, Volume2, VolumeX } from "lucide-react";
import { useEffect, useRef, type KeyboardEvent } from "react";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/form";
import { cancelSpeech, plainSpeech, speak, speechSupport } from "@/lib/speech";
import { cn } from "@/lib/utils";
import { useAssistant } from "./context";
import { MESSAGE_MAX } from "./history";
import { ReplyView } from "./ReplyView";
import { useVoiceInput } from "./useVoiceInput";

export const SUGGESTIONS = ["Hồ sơ nào cần xem trước hôm nay?", "Vì sao hồ sơ mới nhất bị nghi giả?", "Tuần này có bao nhiêu hồ sơ cần thêm bằng chứng?"] as const;

/** The counter shows from this length on, before the limit is hit. */
const COUNTER_FROM = 400;
const LOW_LEFT = 5;

/**
 * The chat itself (docs/13-ui-assistant.md §3): fixed note, suggestions, bubbles, the box to type in. It only asks and
 * shows; it has no button that decides, changes a label or messages the buyer.
 */
export function AssistantPanel({ className }: { className?: string }) {
  const { messages, pending, draft, setDraft, error, locked, left, send, readAloud, setReadAloud } = useAssistant();
  const box = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const length = draft.trim().length;
  const tooLong = length > MESSAGE_MAX;
  const waiting = pending !== null;
  const canSend = !waiting && !locked && length > 0 && !tooLong;
  const support = speechSupport();
  const voice = useVoiceInput({ draft, setDraft, send, disabled: waiting || locked });
  // The newest answer already there when the panel opens is never read: only one that arrives while it is open.
  const spoken = useRef(messages.at(-1)?.id ?? 0);

  // Newest message in view (jsdom has no scrollIntoView).
  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "end" });
  }, [messages.length, pending, error]);

  useEffect(() => {
    const last = messages.at(-1);
    if (!last || last.role !== "assistant" || last.id === spoken.current) return;
    spoken.current = last.id;
    if (readAloud) speak(plainSpeech(last.reply.answer_vi));
  }, [messages, readAloud]);

  // Closing the chat (the drawer, the folded column) stops the voice.
  useEffect(() => cancelSpeech, []);

  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      if (canSend) void send();
    }
  };

  return (
    <section aria-label="Trợ lý" className={cn("flex min-h-0 flex-col rounded-2xl border border-slate-200/80 bg-white/90 shadow-xs backdrop-blur-sm dark:border-slate-800 dark:bg-slate-900/90", className)}>
      <header className="flex flex-col gap-1 border-b border-slate-200/70 px-4 py-3 dark:border-slate-800">
        <div className="flex items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900 dark:text-slate-100">
            <span className="flex size-7 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-600 to-violet-600 text-white">
              <Bot className="size-4" aria-hidden />
            </span>
            Trợ lý
          </h2>
          {support.speak && (
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className={cn("size-8", readAloud && "bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300")}
              aria-label="Đọc câu trả lời"
              aria-pressed={readAloud}
              onClick={() => setReadAloud(!readAloud)}
            >
              {readAloud ? <Volume2 className="size-4" aria-hidden /> : <VolumeX className="size-4" aria-hidden />}
            </Button>
          )}
        </div>
        <p className="text-xs text-slate-500 dark:text-slate-400">Trợ lý chỉ đọc dữ liệu, không quyết định thay bạn.</p>
        {left !== null && left < LOW_LEFT && (
          <p className="text-xs font-medium text-amber-700 dark:text-amber-400" data-testid="assistant-left">
            Còn {left} câu hỏi hôm nay.
          </p>
        )}
      </header>

      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-4 py-3" role="log" aria-live="polite" aria-label="Cuộc trò chuyện">
        {messages.length === 0 && !waiting && (
          <div className="flex flex-col gap-2" data-testid="assistant-suggestions">
            {SUGGESTIONS.map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => {
                  setDraft(s);
                  box.current?.focus();
                }}
                className="cursor-pointer rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-left text-sm text-slate-700 transition-colors hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700 dark:border-slate-700 dark:bg-slate-800/60 dark:text-slate-200 dark:hover:border-indigo-500/60 dark:hover:bg-indigo-950/50 dark:hover:text-indigo-300"
              >
                {s}
              </button>
            ))}
          </div>
        )}
        {messages.map((m) =>
          m.role === "user" ? (
            <Bubble key={m.id} mine>
              {m.text}
            </Bubble>
          ) : (
            <Bubble key={m.id}>
              <ReplyView reply={m.reply} />
            </Bubble>
          ),
        )}
        {waiting && (
          <>
            <Bubble mine>{pending}</Bubble>
            <p role="status" className="flex items-center gap-2 text-sm text-slate-500 dark:text-slate-400" data-testid="assistant-waiting">
              <Loader2 className="size-4 animate-spin text-indigo-500" aria-hidden />
              Trợ lý đang xem dữ liệu…
            </p>
          </>
        )}
        <div ref={end} />
      </div>

      <div className="flex flex-col gap-2 border-t border-slate-200/70 p-3 dark:border-slate-800">
        {error && (
          <Alert tone={error.kind === "rate_limited" || error.kind === "daily_cap" ? "warning" : "error"} data-testid="assistant-error">
            <span>{error.message}</span>
            {(error.kind === "unavailable" || error.kind === "network") && (
              <Button variant="outline" size="sm" className="mt-2 block" onClick={() => void send()}>
                Thử lại
              </Button>
            )}
          </Alert>
        )}
        <div className="flex items-end gap-2">
          <Textarea
            ref={box}
            aria-label="Câu hỏi cho trợ lý"
            rows={2}
            className="min-h-[3.25rem] min-w-0 resize-none text-sm"
            placeholder="Hỏi về các yêu cầu hoàn hàng của shop…"
            value={draft}
            disabled={waiting || locked}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onKey}
          />
          {voice.supported && (
            <Button
              type="button"
              variant="outline"
              size="icon"
              aria-label="Nói câu hỏi"
              aria-pressed={voice.listening}
              disabled={waiting || locked}
              className={cn("shrink-0", voice.listening && "border-rose-300 bg-rose-50 text-rose-700 dark:border-rose-500/60 dark:bg-rose-950/50 dark:text-rose-300")}
              onClick={voice.toggle}
            >
              {voice.listening ? <Square className="size-4 animate-pulse" aria-hidden /> : <Mic className="size-4" aria-hidden />}
            </Button>
          )}
          <Button type="button" size="icon" aria-label="Gửi câu hỏi" disabled={!canSend} onClick={() => void send()}>
            <SendHorizontal className="size-4" aria-hidden />
          </Button>
        </div>
        {voice.error && (
          <p role="status" className="text-xs text-slate-500 dark:text-slate-400" data-testid="assistant-voice-error">
            {voice.error}
          </p>
        )}
        {length >= COUNTER_FROM && (
          <p className={cn("text-right text-xs", tooLong ? "font-medium text-rose-600 dark:text-rose-400" : "text-slate-500 dark:text-slate-400")} data-testid="assistant-counter">
            {length}/{MESSAGE_MAX}
          </p>
        )}
      </div>
    </section>
  );
}

function Bubble({ mine = false, children }: { mine?: boolean; children: React.ReactNode }) {
  return (
    <div className={cn("flex", mine ? "justify-end" : "justify-start")}>
      <div
        className={cn(
          "max-w-[92%] rounded-2xl px-3.5 py-2.5 text-sm break-words",
          mine
            ? "whitespace-pre-wrap bg-gradient-to-br from-indigo-600 to-violet-600 text-white"
            : "border border-slate-200/80 bg-slate-50 text-slate-800 dark:border-slate-700 dark:bg-slate-800/70 dark:text-slate-100",
        )}
      >
        {children}
      </div>
    </div>
  );
}
