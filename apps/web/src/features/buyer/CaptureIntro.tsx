import type { S } from "@/api/client";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

/** W-13: what to prepare, then the user gesture that opens the camera. */
export function CaptureIntro({
  request,
  onStart,
  pending,
  error,
}: {
  request: S<"BuyerRequest">;
  onStart: () => void;
  pending: boolean;
  error: string | null;
}) {
  const resuming = request.activeChallengeId !== null;
  const left = request.challengesMax - request.challengesUsed;
  return (
    <Card className="mx-auto max-w-lg">
      <CardHeader>
        <CardTitle>{resuming ? "Tiếp tục phiên chụp" : "Chuẩn bị chụp ảnh bằng chứng"}</CardTitle>
        <CardDescription>
          Hồ sơ {request.requestCode} · {request.product.name}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        {request.lastChallengeStatus === "expired" && !resuming && (
          <Alert tone="warning">Phiên chụp đã hết hạn, còn {left} lượt.</Alert>
        )}
        <ul className="list-disc space-y-1 pl-5 text-slate-700">
          <li>Chuẩn bị một tờ giấy và bút: nhịp đầu tiên yêu cầu viết một mã ngẫu nhiên.</li>
          <li>Có 4 nhịp, mỗi nhịp có thời gian giới hạn. Mỗi nhịp được chụp tối đa 2 lần.</li>
          <li>Chỉ chụp trực tiếp bằng camera, không chọn ảnh có sẵn.</li>
          <li>Giữ trang này mở trong khi chụp.</li>
        </ul>
        {error && <Alert tone="error">{error}</Alert>}
        <Button size="lg" onClick={onStart} disabled={pending}>
          {pending ? "Đang mở camera…" : resuming ? "Tiếp tục chụp" : "Bắt đầu chụp"}
        </Button>
      </CardContent>
    </Card>
  );
}
