import type { RequestItemView } from "@refundguard/contracts/types";
import { LabelBadge } from "@/components/LabelBadge";
import { SignalRow } from "@/components/SignalRow";
import { Alert } from "@/components/ui/alert";
import { ACTION_VI, GROUP_VI, labelReasonVi } from "@/lib/sellerLabels";

/** Label, score, hard rules, 6 signals and the suggested action of one item. AI suggests; the seller decides. */
export function VerdictSummary({ item, onRef }: { item: RequestItemView; onRef?: (image: string, cell: string) => void }) {
  const v = item.verdict;
  const c = item.classification;
  const reason = labelReasonVi(item);
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        {item.label && <LabelBadge label={item.label} score={item.trust_score} />}
        <span className="text-sm font-medium text-slate-600 dark:text-slate-400">{GROUP_VI[c.group]}</span>
      </div>
      {reason && (
        <p data-testid="label-reason" className="-mt-1 text-xs leading-relaxed text-slate-600 dark:text-slate-400">
          {reason}
        </p>
      )}
      {c.product_mismatch && <Alert tone="warning">Lời khiếu nại có vẻ không khớp sản phẩm. {c.product_mismatch_note_vi}</Alert>}
      {item.label === "not_photo_verified" && (
        <Alert tone="info">Khiếu nại này không chứng minh được bằng ảnh (thiếu hàng, giao chậm…). Hệ thống chỉ chuyển tiếp, không chấm điểm.</Alert>
      )}
      {v && (
        <>
          <p className="text-sm leading-relaxed text-slate-800 dark:text-slate-200">{v.summary_vi}</p>
          <p className="rounded-xl bg-indigo-50/70 px-3 py-2 text-sm font-semibold text-indigo-900 dark:bg-indigo-950/50 dark:text-indigo-200">
            {ACTION_VI[v.suggested_action]}
          </p>
          {v.hard_rules.length > 0 && (
            <Alert tone="error">
              <ul className="list-disc pl-4">
                {v.hard_rules.map((h) => (
                  <li key={h.code}>{h.message_vi}</li>
                ))}
              </ul>
            </Alert>
          )}
          <div className="flex flex-col divide-y divide-slate-200/70 overflow-hidden rounded-xl border border-slate-200/80 bg-white/60 dark:divide-slate-800 dark:border-slate-800 dark:bg-slate-950/40">
            {v.signals.map((s) => (
              <SignalRow key={s.key} signal={s} onRef={onRef} />
            ))}
          </div>
        </>
      )}
    </div>
  );
}
