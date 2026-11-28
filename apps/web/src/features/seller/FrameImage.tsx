import { useState } from "react";

/** G15: presigned URLs expire; on the first load error refetch the detail once (fresh URLs), then give up. */
export function FrameImage({ src, alt, onExpired, className }: { src: string; alt: string; onExpired: () => void; className?: string }) {
  const [retried, setRetried] = useState(false);
  const [failed, setFailed] = useState(false);
  if (failed) return <div className={`flex items-center justify-center bg-slate-100 text-xs text-slate-500 ${className ?? ""}`}>Không tải được ảnh</div>;
  return (
    <img
      src={src}
      alt={alt}
      loading="lazy"
      className={className}
      onError={() => {
        if (!retried) {
          setRetried(true);
          onExpired();
        } else setFailed(true);
      }}
    />
  );
}
