import type { DecisionRequest, RequestDetail, SellerDecision } from "@refundguard/contracts/types";
import { useState } from "react";
import { errorMessageVi } from "@/api/errors";
import { CopyButton } from "@/components/CopyButton";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Label, Textarea } from "@/components/ui/form";
import { DECISION_VI } from "@/lib/sellerLabels";

const DECISIONS: SellerDecision[] = ["refund", "request_more_evidence", "reject"];

/** The seller's decision (endpoint 15), with the AI's reply draft for the chosen action ready to copy. */
export function DecisionPanel({
  detail,
  onDecide,
  pending,
  error,
}: {
  detail: RequestDetail;
  onDecide: (body: DecisionRequest) => void;
  pending: boolean;
  error: unknown;
}) {
  const [choice, setChoice] = useState<SellerDecision | null>(detail.decision?.decision ?? null);
  const [note, setNote] = useState(detail.decision?.note ?? "");
  if (detail.status === "assessing") return <Alert tone="info">Đang thẩm định… trang tự cập nhật.</Alert>;
  if (detail.status === "capturing") return <Alert tone="info">Người mua đang chụp.</Alert>;
  if (detail.status !== "ready" && detail.status !== "needs_human") return null;
  const draft = choice ? detail.verdict?.reply_drafts[choice] : undefined;
  return (
    <div className="flex flex-col gap-3" data-testid="decision-panel">
      {detail.status === "needs_human" && <Alert tone="warning">Thẩm định tự động không xong. Bạn xem ảnh và tự quyết định.</Alert>}
      {detail.decision && (
        <p className="text-sm text-slate-600">
          Đã quyết định: <strong>{DECISION_VI[detail.decision.decision]}</strong> lúc {new Date(detail.decision.decided_at).toLocaleString("vi-VN")}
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
          {draft !== undefined && (
            <>
              <Label htmlFor="reply-draft">Tin nhắn soạn sẵn</Label>
              <Textarea id="reply-draft" readOnly value={draft} />
              <CopyButton text={draft} className="self-start">
                Sao chép tin nhắn
              </CopyButton>
            </>
          )}
          <Label htmlFor="decision-note">Ghi chú nội bộ</Label>
          <Textarea id="decision-note" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
          {error != null && <Alert tone="error">{errorMessageVi(error)}</Alert>}
          <Button disabled={pending} onClick={() => onDecide({ decision: choice, note: note.trim() || null })}>
            {pending ? "Đang lưu…" : `Xác nhận: ${DECISION_VI[choice]}`}
          </Button>
        </div>
      )}
    </div>
  );
}
