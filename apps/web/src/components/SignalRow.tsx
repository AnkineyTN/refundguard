import type { Signal } from "@refundguard/contracts/types";
import { SIGNAL_STATUS_VI, SIGNAL_VI, slotVi } from "@/lib/sellerLabels";
import { cn } from "@/lib/utils";

const TONE = {
  pass: "bg-emerald-500 shadow-xs shadow-emerald-500/50",
  fail: "bg-rose-500 shadow-xs shadow-rose-500/50",
  unclear: "bg-amber-500 shadow-xs shadow-amber-500/50",
  not_applicable: "bg-slate-300 dark:bg-slate-600",
} as const;

export function SignalRow({ signal, onRef }: { signal: Signal; onRef?: (image: string, cell: string) => void }) {
  return (
    <div className="flex flex-col gap-1 p-3 transition-colors hover:bg-slate-50/80 dark:hover:bg-slate-800/40" data-testid={`signal-${signal.key}`}>
      <div className="flex items-center justify-between gap-2 text-sm">
        <span className="flex items-center gap-2 font-medium text-slate-900 dark:text-slate-100">
          <span className={cn("inline-block size-2.5 shrink-0 rounded-full", TONE[signal.status])} />
          {SIGNAL_VI[signal.key]}
        </span>
        <span className="text-xs font-medium text-slate-500 dark:text-slate-400">
          {SIGNAL_STATUS_VI[signal.status]} · trọng số {signal.weight_pct}%
        </span>
      </div>
      <p className="text-xs leading-relaxed text-slate-600 dark:text-slate-400">{signal.explanation_vi}</p>
      {signal.grid_refs.length > 0 && onRef && (
        <div className="mt-0.5 flex flex-wrap gap-1.5">
          {signal.grid_refs.map((g) => (
            <button
              key={`${g.image}-${g.cell}`}
              type="button"
              className="rounded-md bg-indigo-50 px-2 py-0.5 text-xs font-medium text-indigo-700 transition-colors hover:bg-indigo-100 dark:bg-indigo-950/60 dark:text-indigo-300 dark:hover:bg-indigo-900/70"
              onClick={() => onRef(g.image, g.cell)}
            >
              {slotVi(g.image)} · ô {g.cell}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
