import { Loader2 } from "lucide-react";
import { useEffect } from "react";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useBuyerSession } from "@/queries/buyer";

/** Poll every 2 s for at most 90 s (docs/12-ui-extra-beat.md §2.1). */
export const WAIT_POLL_MS = 2000;
export const WAIT_MAX_MS = 90_000;

/**
 * (P1) After the last first beat: waits while the first assessment runs. The capture page reads the same session query,
 * so extra_pending switches it to the extra beat intro and complete or expired sends it to /done; this component only
 * polls and gives up after 90 s or on an error such as 410 (`onGiveUp`, which goes to /done).
 */
export function AssessmentWait({ onGiveUp }: { onGiveUp: () => void }) {
  const session = useBuyerSession({ pollMs: WAIT_POLL_MS });
  useEffect(() => {
    const id = setTimeout(onGiveUp, WAIT_MAX_MS);
    return () => clearTimeout(id);
  }, [onGiveUp]);
  useEffect(() => {
    if (session.isError) onGiveUp();
  }, [session.isError, onGiveUp]);
  return (
    <Card className="animate-fade-in mx-auto max-w-md text-center" data-testid="assessment-wait">
      <CardHeader className="items-center">
        <Loader2 className="mb-1 size-10 animate-spin text-indigo-500" aria-hidden />
        <CardTitle role="status">Đang thẩm định, vui lòng chờ…</CardTitle>
        <CardDescription>Giữ trang này mở. Thường mất chưa tới một phút.</CardDescription>
      </CardHeader>
    </Card>
  );
}
