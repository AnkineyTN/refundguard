import type { BeatCompleteResult } from "@refundguard/contracts/types";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const OUTCOME_VI: Record<BeatCompleteResult["outcome"], { label: string; tone: string }> = {
  pass: { label: "Đạt", tone: "bg-emerald-600" },
  fail: { label: "Chưa đạt", tone: "bg-red-600" },
  unclear: { label: "Chưa rõ", tone: "bg-amber-500" },
  late: { label: "Quá hạn", tone: "bg-slate-700" },
};

export function ResultPanel({ result, onNext, pending }: { result: BeatCompleteResult; onNext: () => void; pending: boolean }) {
  const o = OUTCOME_VI[result.outcome];
  const busy = result.next === "retry" && result.outcome === "unclear" && result.attempts_left > 0 && result.hint_vi === "Hệ thống đang bận";
  const action = result.next === "retry" ? (busy ? "Chụp lại" : "Chụp lại (lần 2)") : result.next === "next_beat" ? "Sang nhịp tiếp theo" : "Hoàn tất";
  return (
    <div className="flex flex-col gap-3 rounded-lg bg-white p-4 shadow-lg">
      <div className="flex items-center gap-2">
        <span className={cn("rounded px-2 py-0.5 text-sm font-semibold text-white", o.tone)} data-testid="beat-outcome">
          {o.label}
        </span>
        {result.next !== "retry" && result.outcome !== "pass" && (
          <span className="text-sm text-slate-600">Nhịp này chưa đạt sau 2 lần, chuyển sang nhịp tiếp.</span>
        )}
      </div>
      {result.hint_vi && <p className="text-sm text-slate-700">{busy ? "Hệ thống đang bận, lần này không tính lượt." : result.hint_vi}</p>}
      {result.next === "retry" && !busy && <p className="text-xs text-slate-500">Lần 2 sẽ có hướng dẫn mới, hãy đọc kỹ.</p>}
      <Button size="lg" onClick={onNext} disabled={pending}>
        {pending ? "Đang tải…" : action}
      </Button>
    </div>
  );
}
