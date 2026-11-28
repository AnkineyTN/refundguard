import type { S } from "@/api/client";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const OUTCOME_VI: Record<S<"FrameResult">["outcome"], { label: string; tone: string }> = {
  pass: { label: "Đạt", tone: "bg-emerald-600" },
  fail: { label: "Chưa đạt", tone: "bg-red-600" },
  unclear: { label: "Chưa rõ", tone: "bg-amber-500" },
  late: { label: "Quá hạn", tone: "bg-slate-700" },
};

export function ResultPanel({ result, onNext, pending }: { result: S<"FrameResult">; onNext: () => void; pending: boolean }) {
  const o = OUTCOME_VI[result.outcome];
  const action =
    result.next === "retry" ? "Chụp lại (lần 2)" : result.next === "next_step" ? "Sang nhịp tiếp theo" : "Hoàn tất";
  const busy = result.hintVi?.includes("không tính lượt");
  return (
    <div className="flex flex-col gap-3 rounded-lg bg-white p-4 shadow-lg">
      <div className="flex items-center gap-2">
        <span className={cn("rounded px-2 py-0.5 text-sm font-semibold text-white", o.tone)} data-testid="frame-outcome">
          {o.label}
        </span>
        {result.next === "next_step" && result.stepStatus === "failed" && (
          <span className="text-sm text-slate-600">Nhịp này chưa đạt sau 2 lần, chuyển sang nhịp tiếp.</span>
        )}
      </div>
      {result.hintVi && <p className="text-sm text-slate-700">{result.hintVi}</p>}
      {result.next === "retry" && !busy && <p className="text-xs text-slate-500">Lần 2 sẽ có hướng dẫn mới, hãy đọc kỹ.</p>}
      <Button size="lg" onClick={onNext} disabled={pending}>
        {pending ? "Đang tải…" : busy ? "Chụp lại" : action}
      </Button>
    </div>
  );
}
