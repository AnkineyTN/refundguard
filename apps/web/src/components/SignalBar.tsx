import type { Signal } from "@refundguard/contracts/types";
import { SIGNAL_VI } from "@/lib/sellerLabels";
import { cn } from "@/lib/utils";

const TONE = { ok: "bg-emerald-500", weak: "bg-amber-500", fail: "bg-red-500", skipped: "bg-slate-300" } as const;

export function SignalBar({ signal, weakest, onRef }: { signal: Signal; weakest: boolean; onRef?: (frameId: string) => void }) {
  const skipped = signal.status === "skipped";
  return (
    <div className={cn("flex flex-col gap-1 rounded-md p-2", weakest && "bg-amber-50 ring-1 ring-amber-300")} data-testid={`signal-${signal.key}`}>
      <div className="flex items-center justify-between text-sm">
        <span className={cn("font-medium", skipped && "text-slate-400")}>
          {SIGNAL_VI[signal.key]}
          {weakest && <span className="ml-2 text-xs font-normal text-amber-700">Yếu nhất</span>}
        </span>
        <span className="tabular-nums text-slate-600">{skipped ? "Không áp dụng" : signal.value.toFixed(2)}</span>
      </div>
      <div className="h-2 overflow-hidden rounded bg-slate-100">
        <div className={cn("h-full", TONE[signal.status])} style={{ width: skipped ? "100%" : `${Math.round(signal.value * 100)}%` }} />
      </div>
      <p className="text-xs text-slate-600">{signal.evidence_vi}</p>
      {signal.frame_refs.length > 0 && onRef && (
        <div className="flex flex-wrap gap-1">
          {signal.frame_refs.map((id, i) => (
            <button key={id} className="text-xs text-sky-700 underline" onClick={() => onRef(id)}>
              Khung {i + 1}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
