import type { RequestItemView, RequestStatus, SellerDecision } from "@refundguard/contracts/types";
import { CopyButton } from "@/components/CopyButton";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Label, Textarea } from "@/components/ui/form";
import { DECISION_VI } from "@/lib/sellerLabels";

const DECISIONS: SellerDecision[] = ["refund", "reject", "request_more_evidence"];

/** A decision the seller picked for one item and has not sent yet. */
export interface DecisionDraft {
  decision: SellerDecision;
  note: string;
}

/**
 * The seller's choice for one item, with the 3 reply drafts of its verdict ready to copy. It only picks: the verdict
 * page sends every picked item in one call of endpoint 15.
 */
export function DecisionPanel({
  item,
  status,
  value,
  onChange,
}: {
  item: RequestItemView;
  status: RequestStatus;
  value: DecisionDraft | null;
  onChange: (next: DecisionDraft | null) => void;
}) {
  if (status === "assessing") return <Alert tone="info">Đang thẩm định… trang tự cập nhật.</Alert>;
  if (status === "capturing") return <Alert tone="info">Người mua đang chụp.</Alert>;
  // (P1) awaiting_extra already has the first verdict, so the seller can decide now (AGENTS rule 11).
  if (status !== "ready" && status !== "needs_human" && status !== "awaiting_extra") return null;
  const drafts = item.verdict?.reply_drafts;
  return (
    <div className="flex flex-col gap-3" data-testid={`decision-panel-${item.item_id}`}>
      {status === "needs_human" && <Alert tone="warning">Thẩm định tự động không xong. Bạn xem ảnh và tự quyết định.</Alert>}
      {status === "awaiting_extra" && (
        <p className="text-xs font-medium text-amber-700 dark:text-amber-400" data-testid="extra-cancel-note">
          Quyết định bây giờ sẽ hủy nhịp chụp thêm
        </p>
      )}
      {drafts && (
        <div className="flex flex-col gap-2">
          <p className="text-sm font-semibold text-slate-900 dark:text-slate-100">Tin nhắn soạn sẵn</p>
          {DECISIONS.map((d) => (
            <div key={d} className="flex flex-col gap-1.5 rounded-xl border border-slate-200/80 bg-slate-50/70 p-2.5 text-sm dark:border-slate-800 dark:bg-slate-950/50">
              <span className="text-xs font-semibold text-indigo-600 dark:text-indigo-400">{DECISION_VI[d]}</span>
              <p className="text-slate-700 dark:text-slate-300">{drafts[d]}</p>
              <CopyButton text={drafts[d]} className="self-start">
                Sao chép
              </CopyButton>
            </div>
          ))}
        </div>
      )}
      {item.decision && (
        <p className="rounded-xl bg-slate-100 px-3 py-2 text-sm text-slate-700 dark:bg-slate-800/80 dark:text-slate-300" data-testid="decided">
          Đã quyết định: <strong>{DECISION_VI[item.decision.decision]}</strong> lúc {new Date(item.decision.decided_at).toLocaleString("vi-VN")}
        </p>
      )}
      <div className="flex flex-wrap gap-2" role="group" aria-label="Quyết định cho món này">
        {DECISIONS.map((d) => (
          <Button
            key={d}
            variant={value?.decision === d ? "default" : "outline"}
            aria-pressed={value?.decision === d}
            onClick={() => onChange(value?.decision === d ? null : { decision: d, note: value?.note ?? "" })}
          >
            {DECISION_VI[d]}
          </Button>
        ))}
      </div>
      {value && (
        <div className="animate-fade-in flex flex-col gap-1">
          <Label htmlFor={`decision-note-${item.item_id}`}>Ghi chú nội bộ</Label>
          <Textarea
            id={`decision-note-${item.item_id}`}
            maxLength={1000}
            value={value.note}
            onChange={(e) => onChange({ ...value, note: e.target.value })}
          />
        </div>
      )}
    </div>
  );
}
