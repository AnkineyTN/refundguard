import { Camera, Play, ShieldCheck, ShoppingBag, Sparkles, Store } from "lucide-react";
import { Link } from "react-router";
import { mockedGroups } from "@/api/mode";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";

/** W-01 */
export default function HomePage() {
  const mocking = mockedGroups().length > 0;
  return (
    <div className="animate-fade-in mx-auto flex max-w-xl flex-col gap-5 py-2 sm:py-6">
      <Card className="overflow-hidden border-indigo-200/60 shadow-lg shadow-indigo-500/5 dark:border-indigo-900/40 dark:shadow-indigo-950/40">
        <div className="h-1.5 w-full bg-gradient-to-r from-indigo-500 via-violet-500 to-fuchsia-500" />
        <CardHeader className="gap-3 pb-4">
          <div className="inline-flex w-fit items-center gap-1.5 rounded-full bg-indigo-50 px-3 py-1 text-xs font-semibold text-indigo-700 ring-1 ring-indigo-500/20 dark:bg-indigo-950/70 dark:text-indigo-300 dark:ring-indigo-400/30">
            <Sparkles className="size-3.5" aria-hidden />
            Xác thực bằng chứng thông minh
          </div>
          <CardTitle className="text-2xl font-bold tracking-tight sm:text-3xl">
            <span className="bg-gradient-to-r from-indigo-600 via-violet-600 to-fuchsia-600 bg-clip-text text-transparent dark:from-indigo-400 dark:via-violet-400 dark:to-fuchsia-400">
              Thật Không?
            </span>{" "}
            Xác thực bằng chứng cho yêu cầu hoàn hàng
          </CardTitle>
          <CardDescription className="text-base">
            Người mua nhập mã đơn, chọn một hoặc nhiều sản phẩm bị lỗi rồi chụp các nhịp thử thách ngay trên điện thoại. AI đối chiếu và nêu căn cứ, người bán quyết định.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-5">
          <div className="grid grid-cols-3 gap-2 rounded-xl border border-slate-100 bg-slate-50/80 p-3 text-center text-xs dark:border-slate-800 dark:bg-slate-800/40">
            <div className="flex flex-col items-center gap-1.5">
              <span className="flex size-8 items-center justify-center rounded-lg bg-indigo-100 text-indigo-600 dark:bg-indigo-950 dark:text-indigo-400">
                <ShoppingBag className="size-4" aria-hidden />
              </span>
              <span className="font-medium text-slate-700 dark:text-slate-300">1. Nhập mã đơn</span>
            </div>
            <div className="flex flex-col items-center gap-1.5">
              <span className="flex size-8 items-center justify-center rounded-lg bg-violet-100 text-violet-600 dark:bg-violet-950 dark:text-violet-400">
                <Camera className="size-4" aria-hidden />
              </span>
              <span className="font-medium text-slate-700 dark:text-slate-300">2. Chụp 3 nhịp</span>
            </div>
            <div className="flex flex-col items-center gap-1.5">
              <span className="flex size-8 items-center justify-center rounded-lg bg-emerald-100 text-emerald-600 dark:bg-emerald-950 dark:text-emerald-400">
                <ShieldCheck className="size-4" aria-hidden />
              </span>
              <span className="font-medium text-slate-700 dark:text-slate-300">3. AI đối chiếu</span>
            </div>
          </div>

          <div className="flex flex-col gap-2.5">
            <Link className={buttonVariants({ size: "lg", className: "w-full justify-center" })} to="/demo">
              <Play className="size-4 fill-current" aria-hidden />
              Dùng thử bản demo
            </Link>
            <div className={cn("grid gap-2.5", mocking && "sm:grid-cols-2")}>
              {/* The mock shop exists only in mock builds; on the real build buyers come from a seller's shop link. */}
              {mocking && (
                <Link className={buttonVariants({ variant: "outline", className: "w-full justify-center" })} to="/s/k7m4q2xa">
                  <ShoppingBag className="size-4 text-indigo-600 dark:text-indigo-400" aria-hidden />
                  Tôi là người mua (shop dùng thử)
                </Link>
              )}
              <Link className={buttonVariants({ variant: "outline", className: "w-full justify-center" })} to="/seller/login">
                <Store className="size-4 text-violet-600 dark:text-violet-400" aria-hidden />
                Tôi là người bán
              </Link>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
