import { useNavigate } from "react-router";
import { mockedGroups } from "@/api/mode";
import { CopyButton } from "@/components/CopyButton";
import { QrCode } from "@/components/QrCode";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { usePublicDemo } from "@/queries/public";
import { useDemoLogin } from "@/queries/seller";

/** W-02 (docs/08 §6). */
export default function DemoPage() {
  const demo = usePublicDemo();
  const login = useDemoLogin();
  const navigate = useNavigate();
  const mocking = mockedGroups().length > 0;
  if (demo.isPending) return <p className="p-6 text-center text-sm text-slate-500">Đang tải…</p>;
  if (demo.isError) return <Alert tone="error">Bản demo chưa bật trên máy chủ này.</Alert>;
  const d = demo.data;
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4">
      <Card>
        <CardHeader>
          <CardTitle>Dùng thử RefundGuard</CardTitle>
          <CardDescription>
            Người mua: quét QR bằng điện thoại để mở trang shop. Người bán: đăng nhập nhanh để xem gợi ý của AI và ra quyết định.
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-2">
          <div className="flex flex-col items-center gap-2">
            <QrCode value={d.shopUrl} label={`Mã QR trang shop ${d.shopName}`} />
            <a className="text-sm underline" href={d.shopUrl}>
              {d.shopUrl}
            </a>
            <CopyButton text={d.shopUrl}>Sao chép link shop</CopyButton>
          </div>
          <div className="flex flex-col gap-2 text-sm">
            <p>
              <span className="font-medium">Shop:</span> {d.shopName}
            </p>
            <p>
              <span className="font-medium">Mã đơn gợi ý:</span> {d.suggestedOrderCodes.join(", ")}
            </p>
            <p>
              <span className="font-medium">Người bán:</span> {d.seller.email} / {d.seller.password}
            </p>
            <Button onClick={() => login.mutate(undefined, { onSuccess: () => navigate("/seller") })} disabled={login.isPending}>
              Vào trang người bán (demo)
            </Button>
            {mocking && (
              <Alert tone="warning">
                Bản mock: dữ liệu chỉ lưu trên trình duyệt này. Hãy làm cả vai người mua và người bán trên cùng một thiết bị.
              </Alert>
            )}
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Kịch bản thử</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-3 sm:grid-cols-2">
          {d.scenarios.map((s) => (
            <div key={s.key} className="rounded-md border border-slate-200 p-3 text-sm">
              <p className="font-medium">{s.titleVi}</p>
              <ol className="mt-1 list-decimal pl-5 text-slate-600">
                {s.stepsVi.map((x) => (
                  <li key={x}>{x}</li>
                ))}
              </ol>
              {mocking && (
                <a className="mt-2 inline-block text-xs underline" href={`/s/${d.shopSlug}?scenario=${s.key}`}>
                  Chạy kịch bản này
                </a>
              )}
            </div>
          ))}
          {mocking && (
            <a className="text-sm text-red-700 underline" href="/demo?reset=1">
              Đặt lại dữ liệu demo
            </a>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
