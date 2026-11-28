import { useEffect, useState, type ReactNode } from "react";
import { detectCameraSupport, type CameraSupport } from "@/camera/support";
import { HandoffQr } from "./HandoffQr";

/** Shows W-16 instead of `children` when the device has no usable camera (E-12). */
export function CameraGate({ children }: { children: ReactNode }) {
  const [support, setSupport] = useState<CameraSupport | null>(null);
  useEffect(() => {
    let alive = true;
    detectCameraSupport().then((s) => alive && setSupport(s));
    return () => {
      alive = false;
    };
  }, []);
  if (support === null) return <p className="p-6 text-center text-sm text-slate-500">Đang kiểm tra camera…</p>;
  if (support !== "ok") return <HandoffQr reason={support} />;
  return <>{children}</>;
}
