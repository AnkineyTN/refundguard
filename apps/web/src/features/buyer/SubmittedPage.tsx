import { useMutation } from "@tanstack/react-query";
import { errorMessageVi } from "@/api/errors";
import { api } from "@/api/http";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

/** The buyer only ever sees this; never a score, label or signal (docs/10-web-guide.md §5.6). */
export default function SubmittedPage() {
  const del = useMutation({ mutationFn: () => api("buyer.deleteFrames", {}) });
  return (
    <Card className="mx-auto max-w-md text-center">
      <CardHeader>
        <CardTitle>Đã gửi, người bán sẽ phản hồi</CardTitle>
        <CardDescription>Người bán sẽ phản hồi qua email của bạn. Bạn có thể đóng trang này.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-2">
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
            Xóa ảnh của tôi ngay
          </Button>
        )}
        {del.isError && <Alert tone="error">{errorMessageVi(del.error)}</Alert>}
      </CardContent>
    </Card>
  );
}
