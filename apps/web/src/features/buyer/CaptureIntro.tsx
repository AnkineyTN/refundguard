import type { BuyerSessionItem } from "@refundguard/contracts/types";
import { Camera } from "lucide-react";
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
    <Card className="animate-fade-in mx-auto max-w-lg overflow-hidden border-indigo-200/60 dark:border-indigo-900/40">
      <div className="h-1.5 w-full bg-gradient-to-r from-indigo-500 via-violet-500 to-fuchsia-500" />
      <CardHeader>
        <div className="mb-1 inline-flex w-fit items-center gap-1.5 rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-medium text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
          <Camera className="size-3.5" aria-hidden />
          {beats} nhịp thử thách
        </div>
        <CardTitle>{resuming ? "Tiếp tục phiên chụp" : `Chụp sản phẩm theo ${beats} nhịp`}</CardTitle>
        <CardDescription>
          Bạn sẽ chụp {beats} nhịp, mỗi nhịp 20 giây. Hệ thống tự chụp, bạn chỉ cần làm theo hướng dẫn. Hướng dẫn của từng nhịp chỉ hiện sau khi camera
          đã bật.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        {claimed.length > 0 && (
          <div className="rounded-xl border border-indigo-200/70 bg-indigo-50/70 p-3 dark:border-indigo-800/50 dark:bg-indigo-950/40" data-testid="claimed-items">
            <p className="font-semibold text-indigo-950 dark:text-indigo-200">Bạn đã gửi yêu cầu cho {claimed.length} sản phẩm:</p>
            <ul className="mt-1 list-disc pl-5 text-indigo-900 dark:text-indigo-300">
              {claimedLabels(claimed).map((l) => (
                <li key={l}>{l}</li>
              ))}
            </ul>
          </div>
        )}
        <ul className="list-disc space-y-1.5 pl-5 text-slate-700 dark:text-slate-300">
          <li>
            Sản phẩm khiếu nại thiếu hàng, giao chậm… không cần chụp: shop vẫn nhận đủ yêu cầu của sản phẩm đó. Chỉ sản phẩm bị hỏng, sai mẫu, sai màu hoặc sai
            cỡ mới cần chụp.
          </li>
          {items.some((i) => i.quantity > 1) && <li data-testid="one-unit-note">Mỗi sản phẩm chỉ cần chụp một chiếc.</li>}
          <li>Mỗi nhịp ghi rõ sản phẩm cần chụp. Nhịp chưa đạt được chụp lại 1 lần.</li>
          <li>Bấm "Chụp", ứng dụng tự lấy 3 khung hình liên tiếp. Giữ máy yên.</li>
          <li>Chỉ chụp trực tiếp bằng camera, không chọn ảnh có sẵn.</li>
          <li>Giữ trang này mở trong khi chụp.</li>
        </ul>
        {error && <Alert tone="error">{error}</Alert>}
        <Button size="lg" onClick={onStart} disabled={pending}>
          <Camera className="size-4" aria-hidden />
          {pending ? "Đang mở camera…" : resuming ? "Tiếp tục chụp" : "Bật camera và bắt đầu"}
        </Button>
      </CardContent>
    </Card>
  );
}
