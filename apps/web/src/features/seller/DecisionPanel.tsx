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
 * (F5) An item that has a decision shows it, with the state of its email, and nothing to pick.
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
  if (status === "reopened") return <Alert tone="info">Yêu cầu này đã được mở lại. Người mua sẽ gửi yêu cầu mới; bạn quyết định ở lần gửi mới.</Alert>;
  if (status === "capture_expired") return <Alert tone="info">Người mua không chụp xong trong 30 phút nên không có kết luận.</Alert>;
  // (P1) awaiting_extra already has the first verdict, so the seller can decide now (AGENTS rule 11).
  if (status !== "ready" && status !== "needs_human" && status !== "awaiting_extra") return null;
  // (F5) An item is decided once: with a decision there are no buttons and no note; only reopening the request starts again.
  const decided = Boolean(item.decision);
  return (
    <div className="flex flex-col gap-3" data-testid={`decision-panel-${item.item_id}`}>
      {status === "needs_human" && !decided && <Alert tone="warning">Thẩm định tự động không xong. Bạn xem ảnh và tự quyết định.</Alert>}
      {status === "awaiting_extra" && !decided && (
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
      {!decided && (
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
      )}
      {!decided && value?.decision === "request_more_evidence" && (
        <p className="animate-fade-in text-xs font-medium text-indigo-700 dark:text-indigo-300" data-testid="reopen-note">
          Sản phẩm này sẽ được mở lại để người mua gửi yêu cầu mới và chụp lại.
        </p>
      )}
      {!decided && value && (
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
