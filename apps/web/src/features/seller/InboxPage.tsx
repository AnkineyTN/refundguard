import type { RequestLabel, RequestStatus } from "@refundguard/contracts/types";
import { useState } from "react";
import { Link } from "react-router";
import { errorMessageVi } from "@/api/errors";
import { LabelBadge } from "@/components/LabelBadge";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { DECISION_VI, LABEL_VI, REQUEST_STATUS_VI } from "@/lib/sellerLabels";
import { cn } from "@/lib/utils";
import { useRequests } from "@/queries/seller";

/** Filter tabs of docs/10-web-guide.md §4.4. */
const TABS: { key: string; title: string; label?: RequestLabel; status?: RequestStatus }[] = [
  { key: "all", title: "Tất cả" },
  { key: "suspected_fake", title: LABEL_VI.suspected_fake, label: "suspected_fake" },
  { key: "need_more_evidence", title: LABEL_VI.need_more_evidence, label: "need_more_evidence" },
  { key: "trusted", title: LABEL_VI.trusted, label: "trusted" },
  { key: "not_photo_verified", title: LABEL_VI.not_photo_verified, label: "not_photo_verified" },
  { key: "needs_human", title: "Cần người xem", status: "needs_human" },
];

/** "Yêu cầu hoàn hàng": already sorted by risk on the server, so the order is kept as is. */
export default function InboxPage() {
  const [tab, setTab] = useState(TABS[0]!);
  const list = useRequests(tab.label, tab.status);
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Lọc yêu cầu">
        {TABS.map((t) => (
          <button
            key={t.key}
            role="tab"
            aria-selected={tab.key === t.key}
            onClick={() => setTab(t)}
            className={cn("rounded-md px-3 py-1.5 text-sm", tab.key === t.key ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-700")}
          >
            {t.title}
          </button>
        ))}
      </div>
      {list.isError && <Alert tone="error">{errorMessageVi(list.error)}</Alert>}
      {list.data?.items.length === 0 && <p className="p-6 text-center text-sm text-slate-500">Chưa có yêu cầu nào.</p>}
      <ul className="flex flex-col gap-2">
        {list.data?.items.map((r) => (
          <li key={r.request_id}>
            <Link to={`/seller/requests/${r.request_id}`} className="flex flex-col gap-2 rounded-lg border border-slate-200 bg-white p-3 hover:border-slate-400">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-sm font-medium">{r.order_code}</span>
                <span className="text-xs text-slate-500">{new Date(r.created_at).toLocaleString("vi-VN")}</span>
                {r.is_sample && <Badge variant="outline">Mẫu</Badge>}
                <span className="ml-auto flex items-center gap-2">
                  {r.label ? <LabelBadge label={r.label} score={r.trust_score} /> : null}
                  <Badge variant="secondary">{REQUEST_STATUS_VI[r.status]}</Badge>
                </span>
              </div>
              <ul className="flex flex-col gap-1 text-sm">
                {r.items.map((i) => (
                  <li key={i.item_id} className="flex flex-wrap items-center gap-2">
                    <span>{i.product_name}</span>
                    {i.label && <LabelBadge label={i.label} score={i.trust_score} />}
                    {i.decision && <span className="text-xs text-slate-500">Đã quyết định: {DECISION_VI[i.decision]}</span>}
                  </li>
                ))}
              </ul>
              {r.product_mismatch && <span className="text-xs text-amber-700">Có món không khớp lời khiếu nại</span>}
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
