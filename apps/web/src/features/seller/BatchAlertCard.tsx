import type { S } from "@/api/client";
import { Button } from "@/components/ui/button";
import { DEFECT_VI, formatDateTime } from "@/lib/sellerLabels";
import { usePatchBatchAlert } from "@/queries/seller";

export function BatchAlertCard({ alert }: { alert: S<"BatchAlert"> }) {
  const patch = usePatchBatchAlert();
  return (
    <div className="flex flex-col gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm" data-testid="batch-alert">
      <p className="font-medium text-amber-900">
        Có thể lỗi theo lô: {alert.product.name} ({alert.product.sku})
      </p>
      <p className="text-amber-900">
        {alert.requestCount} hồ sơ "{DEFECT_VI[alert.defectType]}" từ {formatDateTime(alert.windowStart)}: {alert.requestCodes.join(", ")}
      </p>
      <div className="flex gap-2">
        <Button size="sm" disabled={patch.isPending} onClick={() => patch.mutate({ alertId: alert.id, status: "confirmed" })}>
          Xác nhận lỗi lô
        </Button>
        <Button size="sm" variant="outline" disabled={patch.isPending} onClick={() => patch.mutate({ alertId: alert.id, status: "dismissed" })}>
          Bỏ qua
        </Button>
      </div>
    </div>
  );
}
