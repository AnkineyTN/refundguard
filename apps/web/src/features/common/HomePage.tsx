import { Link } from "react-router";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

/** W-01 */
export default function HomePage() {
  return (
    <Card className="mx-auto max-w-lg">
      <CardHeader>
        <CardTitle>Thẩm định yêu cầu hoàn tiền bằng ảnh chụp thử thách</CardTitle>
        <CardDescription>
          Người mua chụp bằng chứng theo chuỗi nhịp ngẫu nhiên ngay trên điện thoại. AI chỉ quan sát và gợi ý, người bán quyết định.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-2">
        <Link className={buttonVariants({ size: "lg" })} to="/demo">
          Dùng thử bản demo
        </Link>
        <Link className={buttonVariants({ variant: "outline" })} to="/s/demo-shop">
          Tôi là người mua (shop demo)
        </Link>
        <Link className={buttonVariants({ variant: "outline" })} to="/seller/login">
          Tôi là người bán
        </Link>
      </CardContent>
    </Card>
  );
}
