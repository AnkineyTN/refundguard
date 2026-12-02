import type { AssistantReply } from "@refundguard/contracts/types";
import { ChevronRight } from "lucide-react";
import { Link } from "react-router";
import { CopyButton } from "@/components/CopyButton";
import { DECISION_VI } from "@/lib/sellerLabels";
import { shortId, splitAnswer } from "./linkify";

const linkClass = "font-mono text-indigo-700 underline underline-offset-2 hover:text-indigo-900 dark:text-indigo-300 dark:hover:text-indigo-100";

/**
 * What the assistant did (`steps`), its answer with the cited request ids as links, the chips of those ids, and the
 * stored reply drafts. Text only: no HTML or Markdown from the answer is ever parsed, and nothing here sends a
 * message or decides (AGENTS rule 11).
 */
export function ReplyView({ reply }: { reply: AssistantReply }) {
  const parts = splitAnswer(reply.answer_vi, reply.cited_request_ids);
  return (
    <div className="flex flex-col gap-2.5" data-testid="assistant-reply">
      {reply.steps.length > 0 && (
        <details className="group text-xs text-slate-500 dark:text-slate-400" data-testid="assistant-steps">
          <summary className="flex cursor-pointer list-none items-center gap-1 font-medium">
            <ChevronRight className="size-3.5 transition-transform group-open:rotate-90" aria-hidden />
            Đã xem {reply.steps.length} mục
          </summary>
          <ul className="mt-1 flex list-disc flex-col gap-0.5 pl-6">
            {reply.steps.map((s, n) => (
              <li key={n}>{s.summary_vi}</li>
            ))}
          </ul>
        </details>
      )}
      <p className="text-sm leading-relaxed whitespace-pre-wrap" data-testid="assistant-answer">
        {parts.map((p, n) =>
          p.kind === "request" ? (
            <Link key={n} to={`/seller/requests/${p.id}`} className={linkClass}>
              {p.text}
            </Link>
          ) : (
            <span key={n}>{p.text}</span>
          ),
        )}
      </p>
      {reply.cited_request_ids.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs" data-testid="assistant-cited">
          <span className="text-slate-500 dark:text-slate-400">Yêu cầu được dẫn</span>
          {reply.cited_request_ids.map((id) => (
            <Link
              key={id}
              to={`/seller/requests/${id}`}
              aria-label={`Mở yêu cầu ${id}`}
              className="rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 font-mono text-indigo-700 hover:bg-indigo-100 dark:border-indigo-800/70 dark:bg-indigo-950/50 dark:text-indigo-300 dark:hover:bg-indigo-900/60"
            >
              …{shortId(id)}
            </Link>
          ))}
        </div>
      )}
      {reply.drafts.length > 0 && (
        <div className="flex flex-col gap-2" data-testid="assistant-drafts">
          <p className="text-xs text-slate-500 dark:text-slate-400">Hệ thống tự gửi email khi bạn gửi quyết định; tin dưới đây chỉ để tham khảo.</p>
          {reply.drafts.map((d, n) => (
            <div key={n} className="flex flex-col gap-1.5 rounded-xl border border-slate-200/80 bg-slate-50/80 p-2.5 text-sm dark:border-slate-700 dark:bg-slate-950/50">
              <span className="text-xs font-semibold text-indigo-600 dark:text-indigo-400">
                {DECISION_VI[d.decision]} · yêu cầu …{shortId(d.request_id)} · sản phẩm {d.item_id}
              </span>
              <p className="whitespace-pre-wrap text-slate-700 dark:text-slate-300">{d.text_vi}</p>
              <CopyButton text={d.text_vi} promptLabel="Sao chép tin nhắn:" className="self-start">
                Sao chép
              </CopyButton>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
