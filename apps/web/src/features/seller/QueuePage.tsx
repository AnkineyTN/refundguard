import { Link, useSearchParams } from "react-router";
import type { S } from "@/api/client";
import { errorMessageVi } from "@/api/errors";
import { LabelBadge } from "@/components/LabelBadge";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { REASON_VI } from "@/lib/labels";
import { formatDateTime, STATUS_VI } from "@/lib/sellerLabels";
import { cn } from "@/lib/utils";
import { useSellerRequests } from "@/queries/seller";

const FILTERS: (S<"RequestStatus"> | "")[] = ["", "awaiting_review", "analyzing", "analysis_failed", "reshoot_requested", "capturing", "accepted", "rejected"];

/** W-22 */
export default function QueuePage() {
  const [params, setParams] = useSearchParams();
  const status = (params.get("status") || undefined) as S<"RequestStatus"> | undefined;
  const q = useSellerRequests(status);
  const items = q.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <div className="flex flex-col gap-3">
      <div className="flex gap-1 overflow-x-auto pb-1">
        {FILTERS.map((f) => (
          <button
            key={f || "all"}
            onClick={() => setParams(f ? { status: f } : {})}
            className={cn("shrink-0 rounded-full border px-3 py-1 text-xs", (status ?? "") === f ? "border-slate-900 bg-slate-900 text-white" : "border-slate-300 bg-white")}
          >
            {f ? STATUS_VI[f] : "Tất cả"}
          </button>
        ))}
      </div>
      {q.isError && <Alert tone="error">{errorMessageVi(q.error)}</Alert>}
      {q.isSuccess && items.length === 0 && <p className="text-sm text-slate-500">Chưa có hồ sơ.</p>}
      <ul className="flex flex-col gap-2">
        {items.map((r) => (
          <li key={r.id}>
            <Link to={`/seller/requests/${r.id}`} className="flex flex-col gap-1 rounded-lg border border-slate-200 bg-white p-3 hover:bg-slate-50" data-testid="request-row">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono font-medium">{r.code}</span>
                <Badge variant="secondary">{STATUS_VI[r.status]}</Badge>
                {r.label && <LabelBadge label={r.label} score={r.score} />}
              </div>
              <p className="text-sm">
                {r.product.name} · {REASON_VI[r.reason]} · Đơn {r.orderCode}
              </p>
              <div className="flex flex-wrap items-center gap-1 text-xs text-slate-500">
                <span>{formatDateTime(r.createdAt)}</span>
                {r.flags.batchAlertId && <Badge variant="warning">Có thể lỗi theo lô</Badge>}
                {r.flags.hardRules.map((h) => (
                  <Badge key={h} variant="danger">
                    {h}
                  </Badge>
                ))}
                {r.flags.lowConfidence && <Badge variant="outline">Độ tin cậy thấp</Badge>}
              </div>
            </Link>
          </li>
        ))}
      </ul>
      {q.hasNextPage && (
        <Button variant="outline" onClick={() => q.fetchNextPage()} disabled={q.isFetchingNextPage}>
          Xem thêm
        </Button>
      )}
    </div>
  );
}
