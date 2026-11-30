import { Link } from "react-router";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

/** W-01 */
export default function HomePage() {
  return (
    <Card className="mx-auto max-w-lg">
      <CardHeader>
        <CardTitle>Thật Không? Xác thực bằng chứng cho yêu cầu hoàn hàng</CardTitle>
        <CardDescription>
          Người mua nhập mã đơn, chọn một hoặc nhiều món bị lỗi rồi chụp các nhịp thử thách ngay trên điện thoại. AI đối chiếu và nêu căn cứ, người bán quyết định.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-2">
        <Link className={buttonVariants({ size: "lg" })} to="/demo">
          Dùng thử bản demo
        </Link>
        <Link className={buttonVariants({ variant: "outline" })} to="/s/k7m4q2xa">
          Tôi là người mua (shop dùng thử)
        </Link>
        <Link className={buttonVariants({ variant: "outline" })} to="/seller/login">
          Tôi là người bán
        </Link>
      </CardContent>
    </Card>
  );
}
