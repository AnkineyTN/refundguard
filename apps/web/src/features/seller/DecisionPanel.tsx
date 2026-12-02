import type { DecisionEmailView, RequestItemView, RequestStatus, SellerDecision } from "@refundguard/contracts/types";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Label, Textarea } from "@/components/ui/form";
import { DECISION_VI } from "@/lib/sellerLabels";
import { EmailStatus } from "./EmailStatus";

const DECISIONS: SellerDecision[] = ["refund", "reject", "request_more_evidence"];

/** A decision the seller picked for one item and has not sent yet. */
export interface DecisionDraft {
  decision: SellerDecision;
  note: string;
}

/**
 * The seller's choice for one item. It only picks: the verdict page sends every picked item in one call of endpoint 15,
 * and the server emails the buyer once per call (E1). `email` is the newest decision email holding this line.
 */
export function DecisionPanel({
  item,
  status,
  value,
  onChange,
  email = null,
}: {
  item: RequestItemView;
  status: RequestStatus;
  value: DecisionDraft | null;
  onChange: (next: DecisionDraft | null) => void;
  email?: DecisionEmailView | null;
}) {
  if (status === "assessing") return <Alert tone="info">Đang thẩm định… trang tự cập nhật.</Alert>;
  if (status === "capturing") return <Alert tone="info">Người mua đang chụp.</Alert>;
  // (F1) A capture that ran out after the verdict is written still has a conclusion: the seller decides on what was captured.
  // One that ran out with none has nothing to decide on: the seller reopens it.
  if (status === "capture_expired" && !item.verdict) {
    return (
      <Alert tone="info" data-testid="no-verdict-note">
        Người mua chưa chụp xong nên chưa có kết luận. Bạn có thể mở lại yêu cầu để người mua chụp lại.
      </Alert>
    );
  }
  // (P1) awaiting_extra already has the first verdict, so the seller can decide now (AGENTS rule 11).
  if (status !== "ready" && status !== "needs_human" && status !== "awaiting_extra" && status !== "capture_expired") return null;
  return (
    <div className="flex flex-col gap-3" data-testid={`decision-panel-${item.item_id}`}>
      {status === "needs_human" && <Alert tone="warning">Thẩm định tự động không xong. Bạn xem ảnh và tự quyết định.</Alert>}
      {status === "capture_expired" && (
        <p className="text-xs font-medium text-amber-700 dark:text-amber-400" data-testid="expired-note">
          Người mua chưa chụp xong. Bạn vẫn quyết định được dựa trên các nhịp đã chụp.
        </p>
      )}
      {status === "awaiting_extra" && (
        <p className="text-xs font-medium text-amber-700 dark:text-amber-400" data-testid="extra-cancel-note">
          Quyết định bây giờ sẽ hủy nhịp chụp thêm
        </p>
      )}
      {item.decision && (
        <p className="rounded-xl bg-slate-100 px-3 py-2 text-sm text-slate-700 dark:bg-slate-800/80 dark:text-slate-300" data-testid="decided">
          Đã quyết định: <strong>{DECISION_VI[item.decision.decision]}</strong> lúc {new Date(item.decision.decided_at).toLocaleString("vi-VN")}
        </p>
      )}
      {item.decision?.decision === "request_more_evidence" && (
        <p className="text-xs text-slate-600 dark:text-slate-400" data-testid="reopened-note">
          Người mua đã gửi lại được sản phẩm này. Email gửi người mua có kèm link shop.
        </p>
      )}
      {email && <EmailStatus email={email} itemId={item.item_id} productName={item.product_name} />}
      <div className="flex flex-wrap gap-2" role="group" aria-label="Quyết định cho sản phẩm này">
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
      {value?.decision === "request_more_evidence" && (
        <p className="animate-fade-in text-xs font-medium text-indigo-700 dark:text-indigo-300" data-testid="reopen-note">
          Sản phẩm này sẽ được mở lại để người mua gửi yêu cầu mới và chụp lại.
        </p>
      )}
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
