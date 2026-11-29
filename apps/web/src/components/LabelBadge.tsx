import type { RequestLabel } from "@refundguard/contracts/types";
import { Badge } from "@/components/ui/badge";
import { LABEL_VI } from "@/lib/sellerLabels";

const VARIANT = { trusted: "success", need_more_evidence: "warning", suspected_fake: "danger", not_photo_verified: "secondary" } as const;

export function LabelBadge({ label, score }: { label: RequestLabel; score?: number | null }) {
  return (
    <Badge variant={VARIANT[label]} data-testid="label-badge">
      {LABEL_VI[label]}
      {label !== "not_photo_verified" && score != null && ` · ${score}`}
    </Badge>
  );
}
