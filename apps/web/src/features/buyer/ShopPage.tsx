import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { errorMessageVi, isApiError } from "@/api/errors";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/form";
import { useLookupMutation, useShop } from "@/queries/buyer";

/** Shop link /s/:shopId: the buyer types the order code; the shop's product list is never shown. */
export default function ShopPage() {
  const { shopId = "" } = useParams();
  const navigate = useNavigate();
  const shop = useShop(shopId);
  const lookup = useLookupMutation(shopId);
  const [code, setCode] = useState("");

  if (shop.isPending) return <p className="p-6 text-center text-sm text-slate-500">Đang tải…</p>;
  if (shop.isError) return <Alert tone="error">{errorMessageVi(shop.error)}</Alert>;

  const err = lookup.error;
  const locked = isApiError(err, "lookup_locked");
  const minutes = locked ? Math.ceil((err.details.retry_after_s ?? 60) / 60) : 0;

  return (
    <Card className="mx-auto max-w-md">
      <CardHeader>
        <CardTitle>Yêu cầu hoàn hàng · {shop.data.shop_name}</CardTitle>
        <CardDescription>Nhập mã đơn hàng shop đã gửi bạn (in trên gói hàng hoặc trong tin nhắn).</CardDescription>
      </CardHeader>
      <CardContent>
        <form
          className="flex flex-col gap-3"
          onSubmit={async (e) => {
            e.preventDefault();
            if (!code.trim()) return;
            const res = await lookup.mutateAsync(code).catch(() => null);
            if (res) navigate(`/s/${shopId}/o/${encodeURIComponent(res.order_code)}`, { state: { lookup: res } });
          }}
        >
          <Label htmlFor="order-code">Mã đơn hàng</Label>
          <Input
            id="order-code"
            autoComplete="off"
            autoCapitalize="characters"
            placeholder="Ví dụ: DH-7K2Q9M"
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
          {err && (
            <Alert tone="error">{locked ? `Bạn đã nhập sai quá nhiều lần. Thử lại sau khoảng ${minutes} phút.` : errorMessageVi(err)}</Alert>
          )}
          <Button type="submit" size="lg" disabled={lookup.isPending || !code.trim() || locked}>
            {lookup.isPending ? "Đang tra mã đơn…" : "Tra mã đơn"}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
