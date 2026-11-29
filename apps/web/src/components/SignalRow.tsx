import type { Signal } from "@refundguard/contracts/types";
import { SIGNAL_STATUS_VI, SIGNAL_VI } from "@/lib/sellerLabels";
import { cn } from "@/lib/utils";

const TONE = { pass: "bg-emerald-500", fail: "bg-red-500", unclear: "bg-amber-500", not_applicable: "bg-slate-300" } as const;

export function SignalRow({ signal, onRef }: { signal: Signal; onRef?: (image: string, cell: string) => void }) {
  return (
    <div className="flex flex-col gap-1 rounded-md p-2" data-testid={`signal-${signal.key}`}>
      <div className="flex items-center justify-between gap-2 text-sm">
        <span className="flex items-center gap-2 font-medium">
          <span className={cn("inline-block size-2.5 rounded-full", TONE[signal.status])} />
          {SIGNAL_VI[signal.key]}
        </span>
        <span className="text-xs text-slate-600">
          {SIGNAL_STATUS_VI[signal.status]} · trọng số {signal.weight_pct}%
        </span>
      </div>
      <p className="text-xs text-slate-600">{signal.explanation_vi}</p>
      {signal.grid_refs.length > 0 && onRef && (
        <div className="flex flex-wrap gap-1">
          {signal.grid_refs.map((g) => (
            <button key={`${g.image}-${g.cell}`} className="text-xs text-sky-700 underline" onClick={() => onRef(g.image, g.cell)}>
              {g.image.replace("beat_", "Nhịp ").replace("reference_", "Ảnh gốc ")} · ô {g.cell}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
