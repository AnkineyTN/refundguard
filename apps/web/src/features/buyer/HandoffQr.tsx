import { CopyButton } from "@/components/CopyButton";
import { QrCode } from "@/components/QrCode";
import { Alert } from "@/components/ui/alert";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { CameraSupport } from "@/camera/support";
import { isInAppBrowser } from "@/camera/support";

const REASON_VI: Record<Exclude<CameraSupport, "ok">, string> = {
  no_api: "Trình duyệt này không mở được camera.",
  no_device: "Thiết bị này không có camera.",
  denied: "Bạn chưa cho phép dùng camera.",
};

/** W-16: continue on a phone by scanning the current URL. */
export function HandoffQr({ reason, url = location.href }: { reason: Exclude<CameraSupport, "ok">; url?: string }) {
  const inApp = isInAppBrowser();
  return (
    <Card className="mx-auto max-w-md">
      <CardHeader>
        <CardTitle>Tiếp tục trên điện thoại</CardTitle>
        <CardDescription>{REASON_VI[reason]} Quét mã QR bằng điện thoại có camera để tiếp tục.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col items-center gap-3">
        <QrCode value={url} label="Mã QR để mở trang này trên điện thoại" />
        <CopyButton text={url}>Sao chép link</CopyButton>
        {inApp && (
          <Alert tone="warning">Bạn đang mở trong ứng dụng (Zalo, Facebook, Gmail…). Hãy mở bằng Safari/Chrome để dùng camera.</Alert>
        )}
        {reason === "denied" && (
          <p className="text-center text-sm text-slate-500">
            Hoặc bật lại quyền camera cho trang này trong cài đặt trình duyệt rồi tải lại trang.
          </p>
        )}
      </CardContent>
    </Card>
  );
}
