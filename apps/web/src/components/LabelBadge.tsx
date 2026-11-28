import type { VerdictLabel } from "@refundguard/contracts/types";
import { Badge } from "@/components/ui/badge";
import { LABEL_VI } from "@/lib/sellerLabels";

const VARIANT = { accept: "success", review: "warning", reject: "danger" } as const;

export function LabelBadge({ label, score }: { label: VerdictLabel; score?: number | null }) {
  return (
    <Badge variant={VARIANT[label]} data-testid="label-badge">
      {LABEL_VI[label]}
      {score != null && ` · ${score}`}
    </Badge>
  );
}
