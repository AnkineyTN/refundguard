import { Link } from "react-router";
import type { S } from "@/api/client";
import { CopyButton } from "@/components/CopyButton";
import { QrCode } from "@/components/QrCode";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { STATUS_VI } from "@/lib/sellerLabels";
import { useBatchAlerts, useSellerMe, useSellerStats } from "@/queries/seller";
import { BatchAlertCard } from "./BatchAlertCard";

const SHOWN: S<"RequestStatus">[] = ["awaiting_review", "analyzing", "analysis_failed", "reshoot_requested", "capturing", "accepted", "rejected"];

/** W-21 */
export default function DashboardPage() {
  const me = useSellerMe();
  const stats = useSellerStats();
  const alerts = useBatchAlerts("new");
  return (
    <div className="flex flex-col gap-4">
      {alerts.data?.map((a) => <BatchAlertCard key={a.id} alert={a} />)}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {SHOWN.map((st) => (
          <Link key={st} to={`/seller/requests?status=${st}`} className="rounded-lg border border-slate-200 bg-white p-3 hover:bg-slate-50">
            <p className="text-2xl font-semibold tabular-nums" data-testid={`stat-${st}`}>
              {stats.data?.byStatus[st] ?? "–"}
            </p>
            <p className="text-xs text-slate-600">{STATUS_VI[st]}</p>
          </Link>
        ))}
      </div>
      {me.data && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Link/QR cho người mua</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col items-start gap-2 sm:flex-row sm:items-center">
            <QrCode value={me.data.shopUrl} size={140} />
            <div className="flex flex-col gap-2 text-sm">
              <a className="break-all underline" href={me.data.shopUrl}>
                {me.data.shopUrl}
              </a>
              <CopyButton text={me.data.shopUrl}>Sao chép link</CopyButton>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
