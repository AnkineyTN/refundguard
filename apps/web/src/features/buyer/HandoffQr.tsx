import { useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useState } from "react";
import { errorMessageVi, isApiError } from "@/api/errors";
import { api } from "@/api/http";
import type { CameraSupport } from "@/camera/support";
import { isInAppBrowser } from "@/camera/support";
import { QrCode } from "@/components/QrCode";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { formatMmSs } from "@/lib/time";

export type HandoffReason = Exclude<CameraSupport, "ok"> | "desktop";

const REASON_VI: Record<HandoffReason, string> = {
  no_api: "Trình duyệt này không mở được camera.",
  no_device: "Thiết bị này không có camera.",
  denied: "Bạn chưa cho phép dùng camera.",
  desktop: "Phần chụp ảnh chỉ làm trên điện thoại.",
};

/**
 * W-16 (B5): a one-time QR (token after `#`, 10 minutes) that moves this capture session to a phone.
 * No name, phone or order data is in the QR. Polls the session to notice when the phone took over.
 */
export function HandoffQr({ reason, pollMs = 3000 }: { reason: HandoffReason; pollMs?: number }) {
  const [handoff, setHandoff] = useState<{ handoff_url: string; expires_at: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());

  const create = useCallback(() => {
    setError(null);
    api("buyer.createHandoff", {})
      .then(setHandoff)
      .catch((e: unknown) => setError(errorMessageVi(e)));
  }, []);
  useEffect(create, [create]);
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);

  const session = useQuery({ queryKey: ["buyer", "session", "handoff"], queryFn: () => api("buyer.session", {}), refetchInterval: pollMs, retry: false });
  const moved = isApiError(session.error, "session_moved");
  if (moved) return <Alert tone="success">Phiên chụp đã chuyển sang điện thoại khác.</Alert>;

  const left = handoff ? Date.parse(handoff.expires_at) - now : 0;
  const expired = handoff !== null && left <= 0;
  return (
    <Card className="mx-auto max-w-md">
      <CardHeader>
        <CardTitle>Tiếp tục trên điện thoại</CardTitle>
        <CardDescription>{REASON_VI[reason]} Quét mã QR bằng camera điện thoại để chụp, phiên của bạn được giữ nguyên.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col items-center gap-3">
        {error && <Alert tone="error">{error}</Alert>}
        {handoff && !expired && (
          <>
            <QrCode value={handoff.handoff_url} label="Mã QR chuyển phiên chụp sang điện thoại" />
            <p className="text-sm text-slate-600">Mã dùng một lần, còn {formatMmSs(left)}.</p>
            <span className="sr-only" data-testid="handoff-url">
              {handoff.handoff_url}
            </span>
          </>
        )}
        {(expired || error) && (
          <Button variant="outline" onClick={create}>
            Tạo mã mới
          </Button>
        )}
        {isInAppBrowser() && (
          <Alert tone="warning">Bạn đang mở trong ứng dụng (Zalo, Facebook, Gmail…). Hãy mở bằng Safari/Chrome để dùng camera.</Alert>
        )}
        {reason === "denied" && (
          <p className="text-center text-sm text-slate-500">Hoặc bật lại quyền camera cho trang này trong cài đặt trình duyệt rồi tải lại trang.</p>
        )}
      </CardContent>
    </Card>
  );
}
