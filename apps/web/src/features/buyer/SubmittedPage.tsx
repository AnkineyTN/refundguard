import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

/** The buyer only ever sees this; never a score, label or signal. */
export default function SubmittedPage() {
  return (
    <Card className="mx-auto max-w-md text-center">
      <CardHeader>
        <CardTitle>Đã gửi, người bán sẽ phản hồi</CardTitle>
        <CardDescription>Shop sẽ liên hệ bạn qua số điện thoại đã nhập. Bạn có thể đóng trang này.</CardDescription>
      </CardHeader>
    </Card>
  );
}
