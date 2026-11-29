import type { RequestDetail } from "@refundguard/contracts/types";
import { LabelBadge } from "@/components/LabelBadge";
import { SignalRow } from "@/components/SignalRow";
import { Alert } from "@/components/ui/alert";
import { ACTION_VI, GROUP_VI } from "@/lib/sellerLabels";

/** Label, score, hard rules, 6 signals and the suggested action. AI suggests; the seller decides. */
export function VerdictSummary({ detail, onRef }: { detail: RequestDetail; onRef?: (image: string, cell: string) => void }) {
  const v = detail.verdict;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        {detail.label && <LabelBadge label={detail.label} score={detail.trust_score} />}
        <span className="text-sm text-slate-600">{GROUP_VI[detail.classification.group]}</span>
      </div>
      {detail.classification.product_mismatch && (
        <Alert tone="warning">Lời khiếu nại có vẻ không khớp sản phẩm. {detail.classification.product_mismatch_note_vi}</Alert>
      )}
      {detail.label === "not_photo_verified" && (
        <Alert tone="info">Khiếu nại này không chứng minh được bằng ảnh (thiếu hàng, giao chậm…). Hệ thống chỉ chuyển tiếp, không chấm điểm.</Alert>
      )}
      {v && (
        <>
          <p className="text-sm">{v.summary_vi}</p>
          <p className="text-sm font-medium">{ACTION_VI[v.suggested_action]}</p>
          {v.hard_rules.length > 0 && (
            <Alert tone="error">
              <ul className="list-disc pl-4">
                {v.hard_rules.map((h) => (
                  <li key={h.code}>{h.message_vi}</li>
                ))}
              </ul>
            </Alert>
          )}
          <div className="flex flex-col divide-y divide-slate-100 rounded-md border border-slate-200">
            {v.signals.map((s) => (
              <SignalRow key={s.key} signal={s} onRef={onRef} />
            ))}
          </div>
        </>
      )}
    </div>
  );
}
