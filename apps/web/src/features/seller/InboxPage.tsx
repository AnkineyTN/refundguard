import type { Order, OrderCode, RequestLabel, RequestStatus } from "@refundguard/contracts/types";
import { ChevronDown } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { errorMessageVi } from "@/api/errors";
import { LabelBadge } from "@/components/LabelBadge";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { lineLabel } from "@/lib/items";
import { ordersByRisk } from "@/lib/orderRisk";
import { LABEL_VI, REQUEST_STATUS_VI } from "@/lib/sellerLabels";
import { cn } from "@/lib/utils";
import { useOrderRequests, useOrders, useRequests } from "@/queries/seller";
import { OrderLines } from "./OrderLines";

/** Filter tabs of docs/10-web-guide.md §4.4; a tab keeps the orders with at least one matching request. */
const TABS: { key: string; title: string; label?: RequestLabel; status?: RequestStatus }[] = [
  { key: "all", title: "Tất cả" },
  { key: "suspected_fake", title: LABEL_VI.suspected_fake, label: "suspected_fake" },
  { key: "need_more_evidence", title: LABEL_VI.need_more_evidence, label: "need_more_evidence" },
  { key: "trusted", title: LABEL_VI.trusted, label: "trusted" },
  { key: "not_photo_verified", title: LABEL_VI.not_photo_verified, label: "not_photo_verified" },
  { key: "needs_human", title: "Cần người xem", status: "needs_human" },
];

/** What happened to one line of the order: the label of its open request, or that request's status. Lines without a request have no note. */
function lineNote(order: Order, itemId: string) {
  const active = order.active_requests.find((r) => r.item_id === itemId);
  if (!active) return null;
  return <span className="text-slate-500">{active.label ? LABEL_VI[active.label] : REQUEST_STATUS_VI[active.status]}</span>;
}

/** Every time the buyer sent a request for this order, newest first (endpoint 13 with order_code=). A row opens the verdict page. */
function Submissions({ orderCode }: { orderCode: OrderCode }) {
  const list = useOrderRequests(orderCode);
  if (list.isPending) return <p className="p-3 text-sm text-slate-500">Đang tải…</p>;
  if (list.isError) return <Alert tone="error">{errorMessageVi(list.error)}</Alert>;
  if (list.data.items.length === 0) return <p className="p-3 text-sm text-slate-500">Chưa có lần gửi nào.</p>;
  return (
    <ul className="flex flex-col gap-2 border-t border-slate-100 pt-2" aria-label={`Các lần gửi yêu cầu của đơn ${orderCode}`}>
      {list.data.items.map((r) => (
        <li key={r.request_id}>
          <Link
            to={`/seller/requests/${r.request_id}`}
            data-testid={`submission-${r.request_id}`}
            className="flex flex-col gap-1 rounded-md border border-slate-200 bg-slate-50 p-2 text-sm hover:border-slate-400"
          >
            <span className="flex flex-wrap items-center gap-2">
              <span className="text-xs text-slate-500">Gửi lúc {new Date(r.created_at).toLocaleString("vi-VN")}</span>
              {r.is_sample && <Badge variant="outline">Mẫu</Badge>}
              <span className="ml-auto flex items-center gap-2">
                {r.label ? <LabelBadge label={r.label} score={r.trust_score} /> : null}
                <Badge variant="secondary">{REQUEST_STATUS_VI[r.status]}</Badge>
              </span>
            </span>
            <span>{r.items.map(lineLabel).join(", ")}</span>
            {r.product_mismatch && <span className="text-xs text-amber-700">Có sản phẩm không khớp lời khiếu nại</span>}
          </Link>
        </li>
      ))}
    </ul>
  );
}

/**
 * "Yêu cầu hoàn hàng", managed by order (docs/11-ui-changes.md §3.3): the orders that have had a request, riskiest
 * first, each with the refund note of its lines. Tapping an order opens its submissions underneath; a submission opens
 * the verdict page. The open order lives in the URL (?order=), so coming back from the verdict page keeps it open.
 */
export default function InboxPage() {
  const [tab, setTab] = useState(TABS[0]!);
  const [params, setParams] = useSearchParams();
  const open = params.get("order");
  const orders = useOrders(5000);
  const requests = useRequests(tab.label, tab.status);
  const shown = orders.data && requests.data ? ordersByRisk(orders.data.items, requests.data.items, tab.key !== "all") : [];
  const toggle = (code: string) =>
    setParams(open === code ? {} : { order: code }, { replace: true });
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
      {(orders.isError || requests.isError) && <Alert tone="error">{errorMessageVi(orders.error ?? requests.error)}</Alert>}
      {orders.isPending || requests.isPending ? (
        <p className="p-6 text-center text-sm text-slate-500">Đang tải…</p>
      ) : (
        shown.length === 0 && <p className="p-6 text-center text-sm text-slate-500">Chưa có đơn nào có yêu cầu hoàn hàng.</p>
      )}
      <ul className="flex flex-col gap-2">
        {shown.map((o) => {
          const expanded = open === o.order_code;
          return (
            <li key={o.order_code}>
              <Card data-testid={`inbox-order-${o.order_code}`}>
                <CardContent className="flex flex-col gap-2 pt-4 text-sm">
                  <div
                    role="button"
                    tabIndex={0}
                    aria-expanded={expanded}
                    aria-label={`Đơn ${o.order_code}`}
                    className="flex cursor-pointer items-start gap-2 rounded-md hover:bg-slate-50"
                    onClick={() => toggle(o.order_code)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        toggle(o.order_code);
                      }
                    }}
                  >
                    <div className="flex min-w-0 flex-1 flex-col gap-1">
                      <OrderLines order={o} note={(i) => lineNote(o, i.item_id)} />
                    </div>
                    <ChevronDown className={cn("mt-1 size-4 shrink-0 text-slate-500 transition-transform", expanded && "rotate-180")} aria-hidden />
                  </div>
                  {expanded && <Submissions orderCode={o.order_code} />}
                </CardContent>
              </Card>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
