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
    <img src={src} width={size} height={size} alt={label ?? `Mã QR: ${value}`} className="rounded-md border bg-white" />
  ) : (
    <div style={{ width: size, height: size }} className="animate-pulse rounded-md bg-slate-100" />
  );
}
