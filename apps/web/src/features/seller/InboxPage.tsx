import type { Order, OrderCode, RequestLabel, RequestStatus } from "@refundguard/contracts/types";
import { ChevronDown } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { errorMessageVi } from "@/api/errors";
import { LabelBadge } from "@/components/LabelBadge";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { LineName } from "@/components/LineName";
import { NOT_FOUND_VI, SearchBox } from "@/components/SearchBox";
import { ordersByRisk } from "@/lib/orderRisk";
import { matchOrderCode } from "@/lib/search";
import { LABEL_VI, REQUEST_STATUS_VI } from "@/lib/sellerLabels";
import { cn } from "@/lib/utils";
import { useOrderRequests, useOrders, useProducts, useRequests } from "@/queries/seller";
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
  return <span className="text-xs font-medium text-indigo-600 dark:text-indigo-400">{active.label ? LABEL_VI[active.label] : REQUEST_STATUS_VI[active.status]}</span>;
}

/** Every time the buyer sent a request for this order, newest first (endpoint 13 with order_code=). A row opens the verdict page. */
function Submissions({ orderCode }: { orderCode: OrderCode }) {
  const list = useOrderRequests(orderCode);
  if (list.isPending) return <p className="p-3 text-sm text-slate-500 dark:text-slate-400">Đang tải…</p>;
  if (list.isError) return <Alert tone="error">{errorMessageVi(list.error)}</Alert>;
  if (list.data.items.length === 0) return <p className="p-3 text-sm text-slate-500 dark:text-slate-400">Chưa có lần gửi nào.</p>;
  return (
    <ul className="animate-fade-in flex flex-col gap-2 border-t border-slate-200/70 pt-3 dark:border-slate-800" aria-label={`Các lần gửi yêu cầu của đơn ${orderCode}`}>
      {list.data.items.map((r) => (
        <li key={r.request_id}>
          <Link
            to={`/seller/requests/${r.request_id}`}
            data-testid={`submission-${r.request_id}`}
            className="flex flex-col gap-1.5 rounded-xl border border-slate-200/80 bg-slate-50/80 p-3 text-sm transition-all duration-150 hover:border-indigo-300 hover:bg-indigo-50/40 dark:border-slate-800 dark:bg-slate-950/60 dark:hover:border-indigo-500/50 dark:hover:bg-indigo-950/30"
          >
            <span className="flex flex-wrap items-center gap-2">
              <span className="text-xs text-slate-500 dark:text-slate-400">Gửi lúc {new Date(r.created_at).toLocaleString("vi-VN")}</span>
              {r.is_sample && <Badge variant="outline">Mẫu</Badge>}
              <span className="ml-auto flex items-center gap-2">
                {r.label ? <LabelBadge label={r.label} score={r.trust_score} /> : null}
                <Badge variant="secondary">{REQUEST_STATUS_VI[r.status]}</Badge>
              </span>
            </span>
            <span className="flex flex-wrap items-center gap-x-3 gap-y-1 font-medium text-slate-800 dark:text-slate-200">
              {r.items.map((i) => (
                <LineName key={i.item_id} line={i} />
              ))}
            </span>
            {r.product_mismatch && <span className="text-xs font-medium text-amber-700 dark:text-amber-400">Có sản phẩm không khớp lời khiếu nại</span>}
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
  const products = useProducts();
  const requests = useRequests(tab.label, tab.status);
  const [query, setQuery] = useState("");
  const byTab = orders.data && requests.data ? ordersByRisk(orders.data.items, requests.data.items, tab.key !== "all") : [];
  // The quick search filters what the tab already shows, on the client: no new request, the order of the list is kept.
  const shown = byTab.filter((o) => matchOrderCode(o.order_code, query));
  const toggle = (code: string) =>
    setParams(open === code ? {} : { order: code }, { replace: true });
  return (
    <div className="flex flex-col gap-4">
      <div className="no-scrollbar flex flex-nowrap gap-2 overflow-x-auto pb-1 sm:flex-wrap sm:overflow-visible sm:pb-0" role="tablist" aria-label="Lọc yêu cầu">
        {TABS.map((t) => (
          <button
            key={t.key}
            role="tab"
            aria-selected={tab.key === t.key}
            onClick={() => setTab(t)}
            className={cn(
              "shrink-0 cursor-pointer whitespace-nowrap rounded-full px-3.5 py-1.5 text-sm font-medium transition-all duration-200",
              tab.key === t.key
                ? "bg-gradient-to-r from-indigo-600 to-violet-600 text-white shadow-sm shadow-indigo-500/25 dark:from-indigo-500 dark:to-violet-500"
                : "border border-slate-200 bg-white/80 text-slate-700 hover:border-indigo-300 hover:text-indigo-700 dark:border-slate-700 dark:bg-slate-900/70 dark:text-slate-300 dark:hover:border-indigo-500/50 dark:hover:text-indigo-300",
            )}
          >
            {t.title}
          </button>
        ))}
      </div>
      <SearchBox value={query} onChange={setQuery} placeholder="Tìm theo mã đơn" />
      {(orders.isError || requests.isError) && <Alert tone="error">{errorMessageVi(orders.error ?? requests.error)}</Alert>}
      {orders.isPending || requests.isPending ? (
        <p className="p-6 text-center text-sm text-slate-500 dark:text-slate-400">Đang tải…</p>
      ) : (
        shown.length === 0 && (
          <p className="p-6 text-center text-sm text-slate-500 dark:text-slate-400">{byTab.length > 0 ? NOT_FOUND_VI : "Chưa có đơn nào có yêu cầu hoàn hàng."}</p>
        )
      )}
      <ul className="flex flex-col gap-3">
        {shown.map((o) => {
          const expanded = open === o.order_code;
          return (
            <li key={o.order_code}>
              <Card data-testid={`inbox-order-${o.order_code}`} className="hover:border-indigo-300/80 dark:hover:border-indigo-700/70">
                <CardContent className="flex flex-col gap-3 pt-4 text-sm">
                  <div
                    role="button"
                    tabIndex={0}
                    aria-expanded={expanded}
                    aria-label={`Đơn ${o.order_code}`}
                    className="flex cursor-pointer items-start gap-2 rounded-xl p-1 transition-colors hover:bg-slate-50/80 dark:hover:bg-slate-800/50"
                    onClick={() => toggle(o.order_code)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        toggle(o.order_code);
                      }
                    }}
                  >
                    <div className="flex min-w-0 flex-1 flex-col gap-1.5">
                      <OrderLines order={o} products={products.data?.items} note={(i) => lineNote(o, i.item_id)} />
                    </div>
                    <ChevronDown className={cn("mt-1 size-4 shrink-0 text-slate-500 transition-transform duration-200 dark:text-slate-400", expanded && "rotate-180")} aria-hidden />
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
