import type { DecisionItem, RequestItemView, RequestStatus, SellerDecision } from "@refundguard/contracts/types";
import { useState } from "react";
import { errorMessageVi } from "@/api/errors";
import { CopyButton } from "@/components/CopyButton";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Label, Textarea } from "@/components/ui/form";
import { DECISION_VI } from "@/lib/sellerLabels";

const DECISIONS: SellerDecision[] = ["refund", "reject", "request_more_evidence"];

/** The seller's decision for one item (endpoint 15), with the 3 reply drafts of its verdict ready to copy. */
export function DecisionPanel({
  item,
  status,
  onDecide,
  pending,
  error,
}: {
  item: RequestItemView;
  status: RequestStatus;
  onDecide: (d: DecisionItem) => void;
  pending: boolean;
  error: unknown;
}) {
  const [choice, setChoice] = useState<SellerDecision | null>(item.decision?.decision ?? null);
  const [note, setNote] = useState(item.decision?.note ?? "");
  if (status === "assessing" || status === "awaiting_extra") return <Alert tone="info">Đang thẩm định… trang tự cập nhật.</Alert>;
  if (status === "capturing") return <Alert tone="info">Người mua đang chụp.</Alert>;
  if (status !== "ready" && status !== "needs_human") return null;
  const drafts = item.verdict?.reply_drafts;
  return (
    <div className="flex flex-col gap-3" data-testid={`decision-panel-${item.item_id}`}>
      {status === "needs_human" && <Alert tone="warning">Thẩm định tự động không xong. Bạn xem ảnh và tự quyết định.</Alert>}
      {drafts && (
        <div className="flex flex-col gap-2">
          <p className="text-sm font-medium">Tin nhắn soạn sẵn</p>
          {DECISIONS.map((d) => (
            <div key={d} className="flex flex-col gap-1 rounded border border-slate-100 p-2 text-sm">
              <span className="text-xs font-medium text-slate-500">{DECISION_VI[d]}</span>
              <p>{drafts[d]}</p>
              <CopyButton text={drafts[d]} className="self-start">
                Sao chép
              </CopyButton>
            </div>
          ))}
        </div>
      )}
      {item.decision && (
        <p className="text-sm text-slate-600">
          Đã quyết định: <strong>{DECISION_VI[item.decision.decision]}</strong> lúc {new Date(item.decision.decided_at).toLocaleString("vi-VN")}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        {DECISIONS.map((d) => (
          <Button key={d} variant={choice === d ? "default" : "outline"} onClick={() => setChoice(d)}>
            {DECISION_VI[d]}
          </Button>
        ))}
      </div>
      {choice && (
        <div className="flex flex-col gap-2">
          <Label htmlFor={`decision-note-${item.item_id}`}>Ghi chú nội bộ</Label>
          <Textarea id={`decision-note-${item.item_id}`} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
          {error != null && <Alert tone="error">{errorMessageVi(error)}</Alert>}
          <Button disabled={pending} onClick={() => onDecide({ item_id: item.item_id, decision: choice, note: note.trim() || null })}>
            {pending ? "Đang lưu…" : `Xác nhận: ${DECISION_VI[choice]}`}
          </Button>
        </div>
      )}
    </div>
  );
}
