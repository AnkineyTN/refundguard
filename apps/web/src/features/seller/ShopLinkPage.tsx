import { Download, QrCode as QrIcon } from "lucide-react";
import QRCode from "qrcode";
import { CopyButton } from "@/components/CopyButton";
import { QrCode } from "@/components/QrCode";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useShopLink } from "@/queries/seller";

/** The shop's fixed link and QR, to print on packages or post publicly. */
export default function ShopLinkPage() {
  const link = useShopLink();
  if (!link.data) return <p className="p-6 text-center text-sm text-slate-500 dark:text-slate-400">Đang tải…</p>;
  const url = link.data.shop_url;
  const download = async () => {
    const a = document.createElement("a");
    a.href = await QRCode.toDataURL(url, { width: 1024, margin: 2 });
    a.download = `qr-shop-${link.data.shop_id}.png`;
    a.click();
  };
  return (
    <Card className="animate-fade-in mx-auto max-w-md overflow-hidden border-indigo-200/60 dark:border-indigo-900/40">
      <div className="h-1.5 w-full bg-gradient-to-r from-indigo-500 via-violet-500 to-fuchsia-500" />
      <CardHeader className="items-center text-center">
        <div className="mb-1 inline-flex items-center gap-1.5 rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-medium text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
          <QrIcon className="size-3.5" aria-hidden />
          In lên gói hàng
        </div>
        <CardTitle>Link và mã QR của shop</CardTitle>
        <CardDescription>Người mua mở link này, nhập mã đơn và gửi yêu cầu hoàn hàng.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col items-center gap-4">
        <QrCode value={url} label="Mã QR của shop" />
        <p className="w-full break-all rounded-xl border border-slate-200 bg-slate-50/80 px-3 py-2 text-center font-mono text-xs text-slate-700 dark:border-slate-800 dark:bg-slate-950/60 dark:text-slate-300">
          {url}
        </p>
        <div className="flex gap-2">
          <CopyButton text={url}>Sao chép link</CopyButton>
          <Button variant="outline" size="sm" onClick={() => void download()}>
            <Download className="size-3.5" aria-hidden />
            Tải ảnh QR
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
