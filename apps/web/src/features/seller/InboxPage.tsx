import type { RequestStatus } from "@refundguard/contracts/types";
import { useState } from "react";
import { Link } from "react-router";
import { errorMessageVi } from "@/api/errors";
import { LabelBadge } from "@/components/LabelBadge";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Select } from "@/components/ui/form";
import { DECISION_VI, REQUEST_STATUS_VI } from "@/lib/sellerLabels";
import { cn } from "@/lib/utils";
import { useRequests } from "@/queries/seller";

type Tab = "photo" | "not_photo_verified";

/** "Yêu cầu hoàn hàng": sorted by risk on the server; group (c) has its own tab. */
export default function InboxPage() {
  const [tab, setTab] = useState<Tab>("photo");
  const [status, setStatus] = useState<RequestStatus | "">("");
  const list = useRequests(tab === "photo" ? undefined : "not_photo_verified", status || undefined);
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        {(["photo", "not_photo_verified"] as const).map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={cn("rounded-md px-3 py-1.5 text-sm", tab === t ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-700")}
          >
            {t === "photo" ? "Có ảnh xác thực" : "Chưa xác thực bằng ảnh"}
          </button>
        ))}
        <Select aria-label="Lọc theo trạng thái" className="ml-auto w-auto" value={status} onChange={(e) => setStatus(e.target.value as RequestStatus | "")}>
          <option value="">Mọi trạng thái</option>
          {Object.entries(REQUEST_STATUS_VI).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </Select>
      </div>
      {list.isError && <Alert tone="error">{errorMessageVi(list.error)}</Alert>}
      {list.data?.items.length === 0 && <p className="p-6 text-center text-sm text-slate-500">Chưa có yêu cầu nào.</p>}
      <ul className="flex flex-col gap-2">
        {list.data?.items.map((r) => (
          <li key={r.request_id}>
            <Link to={`/seller/requests/${r.request_id}`} className="flex flex-col gap-1 rounded-lg border border-slate-200 bg-white p-3 hover:border-slate-400">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-sm font-medium">{r.order_code}</span>
                <span className="text-sm">{r.product_name}</span>
                {r.is_sample && <Badge variant="outline">Mẫu</Badge>}
                <span className="ml-auto">{r.label ? <LabelBadge label={r.label} score={r.trust_score} /> : <Badge variant="secondary">{REQUEST_STATUS_VI[r.status]}</Badge>}</span>
              </div>
              <div className="flex flex-wrap gap-2 text-xs text-slate-500">
                <span>{new Date(r.created_at).toLocaleString("vi-VN")}</span>
                {r.label && <span>{REQUEST_STATUS_VI[r.status]}</span>}
                {r.decision && <span>Đã quyết định: {DECISION_VI[r.decision]}</span>}
                {r.product_mismatch && <span className="text-amber-700">Không khớp sản phẩm</span>}
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
