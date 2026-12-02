import type { BuyerSession } from "@refundguard/contracts/types";
import { useMutation } from "@tanstack/react-query";
import { CheckCircle2, ImagePlus, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { errorMessageVi } from "@/api/errors";
import { api } from "@/api/http";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Countdown } from "@/components/Countdown";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { createServerClock, deviceClock } from "@/lib/time";
import { useBuyerSession } from "@/queries/buyer";
import { capturedFrom, claimedFrom, claimedLabels, extraItemsText } from "./claimed";

/** Poll every 5 s while the session waits (docs/12-ui-extra-beat.md §2.3). */
export const DONE_POLL_MS = 5000;

/**
 * (P1) The invitation to photograph one more beat, counted down to extra_expires_at with the server's clock
 * (server_now), never the device clock as the reference (§2.4). It hides itself at 0.
 */
function ExtraInvite({ session, onCapture }: { session: BuyerSession; onCapture: () => void }) {
  const clock = useMemo(() => (session.server_now ? createServerClock(session.server_now) : deviceClock), [session.server_now]);
  const [expiredFor, setExpiredFor] = useState<string | null>(null);
  const deadline = session.extra_expires_at;
  if (!deadline || expiredFor === deadline) return null;
  return (
    <div className="animate-pop-in flex flex-col gap-2.5 rounded-xl border border-amber-300/80 bg-amber-50/90 p-3.5 text-left text-sm dark:border-amber-800/60 dark:bg-amber-950/40" data-testid="extra-invite">
      <p className="font-semibold text-amber-950 dark:text-amber-200">Người bán cần thêm 1 nhịp chụp cho {extraItemsText(session.extra_items ?? [])}</p>
      <p className="flex items-center gap-2 text-amber-900 dark:text-amber-300">
        Còn lại: <Countdown deadlineAt={deadline} clock={clock} onExpire={() => setExpiredFor(deadline)} />
      </p>
      <Button onClick={onCapture}>
        <ImagePlus className="size-4" aria-hidden />
        Chụp thêm
      </Button>
    </div>
  );
}

/** The buyer only ever sees this; never a score, label or signal (docs/10-web-guide.md §5.6). */
export default function SubmittedPage() {
  const del = useMutation({ mutationFn: () => api("buyer.deleteFrames", {}) });
  // Arriving straight from the form (no capture) means no item needed photos.
  const state = useLocation().state as unknown;
  const claimed = claimedFrom(state);
  const captured = capturedFrom(state);
  const navigate = useNavigate();
  // Only a buyer who came from the capture session has one; the group (c) only flow never calls endpoint 21.
  const session = useBuyerSession({ pollMs: DONE_POLL_MS, enabled: captured });
  const invite = captured && !session.isError && session.data?.status === "extra_pending" ? session.data : null;
  return (
    <Card className="animate-pop-in mx-auto max-w-md overflow-hidden border-emerald-200/70 text-center dark:border-emerald-900/50">
      <div className="h-1.5 w-full bg-gradient-to-r from-emerald-500 to-teal-500" />
      <CardHeader className="items-center">
        <div className="mb-1 flex size-14 items-center justify-center rounded-full bg-emerald-100 text-emerald-600 shadow-sm shadow-emerald-500/20 dark:bg-emerald-950/70 dark:text-emerald-400">
          <CheckCircle2 className="size-8" aria-hidden />
        </div>
        <CardTitle>Đã gửi, người bán sẽ phản hồi</CardTitle>
        <CardDescription>Người bán sẽ phản hồi qua email của bạn. Bạn có thể đóng trang này.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {invite && <ExtraInvite session={invite} onCapture={() => navigate("/capture", { state })} />}
        {claimed.length > 0 && (
          <p className="rounded-xl bg-slate-50 p-3 text-sm text-slate-700 dark:bg-slate-800/60 dark:text-slate-300" data-testid="claimed-items">
            {captured
              ? `Sản phẩm đã gửi: ${claimedLabels(claimed).join(", ")}.`
              : `Shop đã nhận đủ yêu cầu cho ${claimed.length} sản phẩm (${claimedLabels(claimed).join(", ")}). Các sản phẩm này không cần chụp ảnh.`}
          </p>
        )}
        {del.isSuccess ? (
          <Alert tone="success">Đã xoá ảnh bạn chụp.</Alert>
        ) : (
          <Button
            variant="outline"
            disabled={del.isPending}
            onClick={() => {
              if (window.confirm("Xoá ngay mọi ảnh bạn đã chụp? Người bán sẽ không xem được ảnh nữa.")) del.mutate();
            }}
          >
            <Trash2 className="size-4" aria-hidden />
            Xóa ảnh của tôi ngay
          </Button>
        )}
        {del.isError && <Alert tone="error">{errorMessageVi(del.error)}</Alert>}
      </CardContent>
    </Card>
  );
}
