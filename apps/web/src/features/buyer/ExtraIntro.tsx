import type { BuyerSession } from "@refundguard/contracts/types";
import { ImagePlus } from "lucide-react";
import { useMemo } from "react";
import { Countdown } from "@/components/Countdown";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { createServerClock, deviceClock } from "@/lib/time";
import { extraItemsText } from "./claimed";

/**
 * (P1) Intro of the extra beat phase (docs/12-ui-extra-beat.md §2.2): which lines, how long the invitation lasts, and
 * the user gesture that opens the camera (required on iOS). Never shows a score, label, signal or reason (§2.5).
 */
export function ExtraIntro({
  session,
  onStart,
  onExpire,
  error,
}: {
  session: BuyerSession;
  onStart: () => void;
  onExpire: () => void;
  error: string | null;
}) {
  const clock = useMemo(() => (session.server_now ? createServerClock(session.server_now) : deviceClock), [session.server_now]);
  const items = session.extra_items ?? [];
  return (
    <Card className="animate-fade-in mx-auto max-w-lg overflow-hidden border-amber-200/70 dark:border-amber-900/50" data-testid="extra-intro">
      <div className="h-1.5 w-full bg-gradient-to-r from-amber-400 to-orange-500" />
      <CardHeader>
        <div className="mb-1 inline-flex w-fit items-center gap-1.5 rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-800 dark:bg-amber-950/60 dark:text-amber-300">
          <ImagePlus className="size-3.5" aria-hidden />
          Chụp thêm
        </div>
        <CardTitle>Cần chụp thêm 1 nhịp cho {extraItemsText(items)}</CardTitle>
        <CardDescription>Mỗi sản phẩm chụp thêm 1 nhịp, 20 giây như trước. Hướng dẫn chỉ hiện sau khi camera đã bật.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        {session.extra_expires_at && (
          <p className="flex items-center gap-2 text-slate-600 dark:text-slate-400">
            Còn lại để chụp thêm: <Countdown deadlineAt={session.extra_expires_at} clock={clock} onExpire={onExpire} />
          </p>
        )}
        {error && <Alert tone="error">{error}</Alert>}
        <Button size="lg" onClick={onStart}>
          <ImagePlus className="size-4" aria-hidden />
          Chụp thêm
        </Button>
      </CardContent>
    </Card>
  );
}
