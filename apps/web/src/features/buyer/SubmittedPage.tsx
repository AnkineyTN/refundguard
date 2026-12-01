import { useMutation } from "@tanstack/react-query";
import { CheckCircle2, Trash2 } from "lucide-react";
import { useLocation } from "react-router";
import { errorMessageVi } from "@/api/errors";
import { api } from "@/api/http";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { capturedFrom, claimedFrom, claimedLabels } from "./claimed";

/** The buyer only ever sees this; never a score, label or signal (docs/10-web-guide.md §5.6). */
export default function SubmittedPage() {
  const del = useMutation({ mutationFn: () => api("buyer.deleteFrames", {}) });
  // Arriving straight from the form (no capture) means no item needed photos.
  const state = useLocation().state as unknown;
  const claimed = claimedFrom(state);
  const captured = capturedFrom(state);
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
        {claimed.length > 0 && (
          <p className="rounded-xl bg-slate-50 p-3 text-sm text-slate-700 dark:bg-slate-800/60 dark:text-slate-300" data-testid="claimed-items">
            {captured
              ? `Sản phẩm đã gửi: ${claimedLabels(claimed).join(", ")}.`
              : `Shop đã nhận đủ yêu cầu cho ${claimed.length} món (${claimedLabels(claimed).join(", ")}). Các món này không cần chụp ảnh.`}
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
