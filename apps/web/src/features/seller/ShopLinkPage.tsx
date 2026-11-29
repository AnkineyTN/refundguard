import QRCode from "qrcode";
import { CopyButton } from "@/components/CopyButton";
import { QrCode } from "@/components/QrCode";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useShopLink } from "@/queries/seller";

/** The shop's fixed link and QR, to print on packages or post publicly. */
export default function ShopLinkPage() {
  const link = useShopLink();
  if (!link.data) return <p className="p-6 text-center text-sm text-slate-500">Đang tải…</p>;
  const url = link.data.shop_url;
  const download = async () => {
    const a = document.createElement("a");
    a.href = await QRCode.toDataURL(url, { width: 1024, margin: 2 });
    a.download = `qr-shop-${link.data.shop_id}.png`;
    a.click();
  };
  return (
    <Card className="mx-auto max-w-md">
      <CardHeader>
        <CardTitle>Link và mã QR của shop</CardTitle>
        <CardDescription>Người mua mở link này, nhập mã đơn và gửi yêu cầu hoàn hàng.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col items-center gap-3">
        <QrCode value={url} label="Mã QR của shop" />
        <p className="break-all text-center font-mono text-sm">{url}</p>
        <div className="flex gap-2">
          <CopyButton text={url}>Sao chép link</CopyButton>
          <Button variant="outline" onClick={() => void download()}>
            Tải ảnh QR
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
