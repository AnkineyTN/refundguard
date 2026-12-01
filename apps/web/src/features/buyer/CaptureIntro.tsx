import type { BuyerSessionItem } from "@refundguard/contracts/types";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { claimedLabels, type ClaimedLine } from "./claimed";

/** W-13: what to expect, then the user gesture that opens the camera (required on iOS). */
export function CaptureIntro({
  claimed = [],
  items = [],
  beats,
  onStart,
  pending,
  error,
  resuming,
}: {
  /** The lines just sent (empty when the page state is lost). */
  claimed?: ClaimedLine[];
  /** The lines to photograph with their quantities, from the server (`BuyerSession.items`). */
  items?: BuyerSessionItem[];
  beats: number;
  onStart: () => void;
  pending: boolean;
  error: string | null;
  resuming: boolean;
}) {
  return (
    <Card className="mx-auto max-w-lg">
      <CardHeader>
        <CardTitle>{resuming ? "Tiếp tục phiên chụp" : `Chụp món hàng theo ${beats} nhịp`}</CardTitle>
        <CardDescription>
          Bạn sẽ chụp {beats} nhịp, mỗi nhịp 20 giây. Hệ thống tự chụp, bạn chỉ cần làm theo hướng dẫn. Hướng dẫn của từng nhịp chỉ hiện sau khi camera
          đã bật.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        {claimed.length > 0 && (
          <div className="rounded-md bg-slate-50 p-3" data-testid="claimed-items">
            <p className="font-medium">Bạn đã gửi yêu cầu cho {claimed.length} món:</p>
            <ul className="list-disc pl-5">
              {claimedLabels(claimed).map((l) => (
                <li key={l}>{l}</li>
              ))}
            </ul>
          </div>
        )}
        <ul className="list-disc space-y-1 pl-5 text-slate-700">
          <li>
            Món khiếu nại thiếu hàng, giao chậm… không cần chụp: shop vẫn nhận đủ yêu cầu của món đó. Chỉ món bị hỏng, sai mẫu, sai màu hoặc sai
            cỡ mới cần chụp.
          </li>
          {items.some((i) => i.quantity > 1) && <li data-testid="one-unit-note">Mỗi sản phẩm chỉ cần chụp một chiếc.</li>}
          <li>Mỗi nhịp ghi rõ món cần chụp. Nhịp chưa đạt được chụp lại 1 lần.</li>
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
