import { useState } from "react";
import type { S } from "@/api/client";
import { errorMessageVi } from "@/api/errors";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/form";
import { useDecision, useRetryAnalysis } from "@/queries/seller";

type Decision = S<"Decision">;
const ACTION_VI: Record<Decision, string> = { accept: "Chấp nhận", reshoot: "Yêu cầu chụp lại", reject: "Từ chối" };

/** Three actions; reshoot only when `canReshoot` (BR-13). The seller decides, the AI only suggests. */
export function DecisionPanel({ detail }: { detail: S<"SellerRequestDetail"> }) {
  const decision = useDecision(detail.id);
  const retry = useRetryAnalysis(detail.id);
  const [action, setAction] = useState<Decision | null>(null);
  const [message, setMessage] = useState("");
  const m = detail.verdict?.messages;
  const prefill: Record<Decision, string> = {
    accept: m?.to_buyer_accept_vi ?? "",
    reshoot: m?.to_buyer_reshoot_vi ?? "",
    reject: m?.to_buyer_reject_vi ?? "",
  };
  const choose = (d: Decision) => {
    setAction(d);
    setMessage(prefill[d]);
  };

  if (detail.status === "analyzing") return <Alert tone="info">Đang phân tích ảnh… trang tự cập nhật.</Alert>;
  const open = detail.status === "awaiting_review" || detail.status === "analysis_failed";
  if (!open) return null;
  const actions: Decision[] = detail.canReshoot ? ["accept", "reshoot", "reject"] : ["accept", "reject"];

  return (
    <div className="flex flex-col gap-3" data-testid="decision-panel">
      {detail.status === "analysis_failed" && (
        <Alert tone="warning" className="flex flex-wrap items-center gap-2">
          Phân tích tự động bị lỗi. Bạn có thể phân tích lại hoặc tự duyệt.
          <Button size="sm" variant="outline" disabled={retry.isPending} onClick={() => retry.mutate()}>
            Phân tích lại
          </Button>
        </Alert>
      )}
      <div className="flex flex-wrap gap-2">
        {actions.map((d) => (
          <Button key={d} variant={action === d ? "default" : d === "reject" ? "outline" : "secondary"} onClick={() => choose(d)}>
            {ACTION_VI[d]}
          </Button>
        ))}
      </div>
      {!detail.canReshoot && detail.status === "awaiting_review" && (
        <p className="text-xs text-slate-500">Người mua đã dùng hết lượt chụp nên không thể yêu cầu chụp lại.</p>
      )}
      {action && (
        <div className="flex flex-col gap-2">
          <label className="text-sm font-medium" htmlFor="messageToBuyer">
            Lời nhắn cho người mua
          </label>
          <Textarea id="messageToBuyer" value={message} maxLength={1000} onChange={(e) => setMessage(e.target.value)} />
          {m?.to_seller_vi && <p className="text-xs text-slate-500">Gợi ý cho shop: {m.to_seller_vi}</p>}
          {decision.isError && <Alert tone="error">{errorMessageVi(decision.error)}</Alert>}
          <Button disabled={decision.isPending} onClick={() => decision.mutate({ decision: action, messageToBuyer: message })}>
            {decision.isPending ? "Đang lưu…" : `Xác nhận: ${ACTION_VI[action]}`}
          </Button>
        </div>
      )}
    </div>
  );
}
