import { Link } from "react-router";
import { mockedGroups } from "@/api/mode";
import { CopyButton } from "@/components/CopyButton";
import { QrCode } from "@/components/QrCode";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { SCENARIO_VI, SCENARIOS } from "@/mocks/store/state";

const SHOP = "k7m4q2xa";

/** /demo: where judges start. Shop link + QR, demo login, and (mock builds) one-click scenarios. */
export default function DemoPage() {
  const shopUrl = `${location.origin}/s/${SHOP}`;
  const mocking = mockedGroups().length > 0;
  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-4">
      <Card>
        <CardHeader>
          <CardTitle>Dùng thử Thật Không?</CardTitle>
          <CardDescription>
            1. Đăng nhập tài khoản dùng thử và bấm "Tạo đơn dùng thử" để có mã đơn riêng. 2. Mở link shop trên điện thoại, nhập mã đơn, chọn một hoặc nhiều sản phẩm và chụp theo hướng dẫn (chỉ cần chụp 1 chiếc mỗi sản phẩm; 1 sản phẩm: 3 nhịp). 3. Quay lại
            tab Yêu cầu hoàn hàng để xem kết luận và ra quyết định.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col items-center gap-3 sm:flex-row sm:items-start">
          <QrCode value={shopUrl} label="Mã QR link shop dùng thử" />
          <div className="flex flex-col gap-2 text-sm">
            <p className="break-all font-mono">{shopUrl}</p>
            <CopyButton text={shopUrl}>Sao chép link shop</CopyButton>
            <Link className={buttonVariants({ variant: "outline" })} to="/seller/login">
              Đăng nhập người bán (SĐT 0912345678, mật khẩu demo1234)
            </Link>
            <p className="text-slate-500">Mã đơn có sẵn: DH-7K2Q9M (2 sản phẩm), DH-3P8XWA (1 sản phẩm), DH-CUP2X2 (2 cốc + 1 tai nghe), DH-TRIAL2 (1 sản phẩm đã có yêu cầu).</p>
          </div>
        </CardContent>
      </Card>
      {mocking && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Kịch bản (bản mock)</CardTitle>
            <CardDescription>Mỗi link đặt kịch bản rồi mở trang shop. Thêm ?reset=1 để xoá dữ liệu.</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-1 text-sm">
            {SCENARIOS.map((s) => (
              <Link key={s} className="underline" to={`/s/${SHOP}?scenario=${s}&latency=fast`} reloadDocument>
                {SCENARIO_VI[s]}
              </Link>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
