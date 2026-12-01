import { FlaskConical, Store } from "lucide-react";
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
    <div className="animate-fade-in mx-auto flex max-w-2xl flex-col gap-5">
      <Card className="overflow-hidden border-indigo-200/70 dark:border-indigo-900/40">
        <div className="h-1.5 w-full bg-gradient-to-r from-indigo-500 via-violet-500 to-fuchsia-500" />
        <CardHeader>
          <CardTitle className="text-xl">Dùng thử Thật Không?</CardTitle>
          <CardDescription>
            1. Đăng nhập tài khoản dùng thử và bấm "Tạo đơn dùng thử" để có mã đơn riêng. 2. Mở link shop trên điện thoại, nhập mã đơn, chọn một hoặc nhiều sản phẩm và chụp theo hướng dẫn (chỉ cần chụp 1 chiếc mỗi sản phẩm; 1 sản phẩm: 3 nhịp). 3. Quay lại
            tab Yêu cầu hoàn hàng để xem kết luận và ra quyết định.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col items-center gap-5 sm:flex-row sm:items-start">
          <div className="shrink-0">
            <QrCode value={shopUrl} label="Mã QR link shop dùng thử" />
          </div>
          <div className="flex min-w-0 flex-1 flex-col gap-3 text-sm">
            <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-3 dark:border-slate-800 dark:bg-slate-950/60">
              <p className="mb-2 break-all font-mono text-xs text-slate-700 dark:text-slate-300">{shopUrl}</p>
              <CopyButton text={shopUrl}>Sao chép link shop</CopyButton>
            </div>
            <Link className={buttonVariants({ variant: "outline", className: "justify-start" })} to="/seller/login">
              <Store className="size-4 text-indigo-600 dark:text-indigo-400" aria-hidden />
              Đăng nhập người bán (SĐT 0912345678, mật khẩu demo1234)
            </Link>
            <div className="rounded-xl bg-indigo-50/70 p-3 text-xs leading-relaxed text-indigo-900 dark:bg-indigo-950/40 dark:text-indigo-200">
              Mã đơn có sẵn: <span className="font-mono font-semibold">DH-7K2Q9M</span> (2 sản phẩm),{" "}
              <span className="font-mono font-semibold">DH-3P8XWA</span> (1 sản phẩm),{" "}
              <span className="font-mono font-semibold">DH-CUP2X2</span> (2 cốc + 1 tai nghe),{" "}
              <span className="font-mono font-semibold">DH-TRIAL2</span> (1 sản phẩm đã có yêu cầu).
            </div>
          </div>
        </CardContent>
      </Card>
      {mocking && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <FlaskConical className="size-4 text-violet-600 dark:text-violet-400" aria-hidden />
              Kịch bản (bản mock)
            </CardTitle>
            <CardDescription>Mỗi link đặt kịch bản rồi mở trang shop. Thêm ?reset=1 để xoá dữ liệu.</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2 text-sm">
            {SCENARIOS.map((s) => (
              <Link
                key={s}
                className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-slate-700 transition-colors hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700 dark:border-slate-700 dark:bg-slate-800/70 dark:text-slate-200 dark:hover:border-indigo-500/60 dark:hover:bg-indigo-950/60 dark:hover:text-indigo-300"
                to={`/s/${SHOP}?scenario=${s}&latency=fast`}
                reloadDocument
              >
                {SCENARIO_VI[s]}
              </Link>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
