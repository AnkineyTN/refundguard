import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

/** W-13: what to expect, then the user gesture that opens the camera (required on iOS). */
export function CaptureIntro({ onStart, pending, error, resuming }: { onStart: () => void; pending: boolean; error: string | null; resuming: boolean }) {
  return (
    <Card className="mx-auto max-w-lg">
      <CardHeader>
        <CardTitle>{resuming ? "Tiếp tục phiên chụp" : "Chụp món hàng theo 3 nhịp"}</CardTitle>
        <CardDescription>Mất khoảng 1 phút. Hướng dẫn của từng nhịp chỉ hiện sau khi camera đã bật.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        <ul className="list-disc space-y-1 pl-5 text-slate-700">
          <li>Có 3 nhịp, mỗi nhịp 20 giây. Nhịp chưa đạt được chụp lại 1 lần.</li>
          <li>Bấm "Chụp", ứng dụng tự lấy 3 khung hình liên tiếp. Giữ máy yên.</li>
          <li>Chỉ chụp trực tiếp bằng camera, không chọn ảnh có sẵn.</li>
          <li>Giữ trang này mở trong khi chụp.</li>
        </ul>
        {error && <Alert tone="error">{error}</Alert>}
        <Button size="lg" onClick={onStart} disabled={pending}>
          {pending ? "Đang mở camera…" : resuming ? "Tiếp tục chụp" : "Bật camera và bắt đầu"}
        </Button>
      </CardContent>
    </Card>
  );
}
