import { useEffect, useState, type ReactNode } from "react";
import { mockedGroups } from "@/api/mode";
import { detectCameraSupport, isMobileUa, type CameraSupport } from "@/camera/support";
import { HandoffQr } from "./HandoffQr";

/** Capture runs only on a phone with a usable camera; otherwise W-16 hands the session over by QR. */
export function CameraGate({ children }: { children: ReactNode }) {
  const [support, setSupport] = useState<CameraSupport | null>(null);
  const [forceHere, setForceHere] = useState(false);
  useEffect(() => {
    let alive = true;
    detectCameraSupport().then((s) => alive && setSupport(s));
    return () => {
      alive = false;
    };
  }, []);
  if (support === null) return <p className="p-6 text-center text-sm text-slate-500 dark:text-slate-400">Đang kiểm tra camera…</p>;
  if (support !== "ok") return <HandoffQr reason={support} />;
  if (!isMobileUa() && !forceHere) {
    return (
      <div className="flex flex-col gap-3">
        <HandoffQr reason="desktop" />
        {mockedGroups().includes("buyer") && (
          <button
            type="button"
            className="text-center text-xs font-medium text-indigo-600 underline-offset-4 hover:underline dark:text-indigo-400"
            onClick={() => setForceHere(true)}
          >
            Bản demo: thử bằng camera của máy này
          </button>
        )}
      </div>
    );
  }
  return <>{children}</>;
}
