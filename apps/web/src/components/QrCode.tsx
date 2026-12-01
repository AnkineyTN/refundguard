import QRCode from "qrcode";
import { useEffect, useState } from "react";

export function QrCode({ value, size = 220, label }: { value: string; size?: number; label?: string }) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    QRCode.toDataURL(value, { width: size, margin: 1 }).then((url) => alive && setSrc(url));
    return () => {
      alive = false;
    };
  }, [value, size]);
  return src ? (
    <div className="rounded-2xl border border-slate-200 bg-white p-3 shadow-sm dark:border-slate-700">
      <img src={src} width={size} height={size} alt={label ?? `Mã QR: ${value}`} className="rounded-lg bg-white" />
    </div>
  ) : (
    <div style={{ width: size, height: size }} className="animate-pulse rounded-2xl bg-slate-100 dark:bg-slate-800" />
  );
}
