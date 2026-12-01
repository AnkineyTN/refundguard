import { useEffect, useRef } from "react";
import { formatMmSs, useRemainingMs, type Clock } from "@/lib/time";
import { cn } from "@/lib/utils";

/** Cosmetic only: the server decides lateness. Never blocks capture. `onExpire` runs once when it reaches 0. */
export function Countdown({ deadlineAt, clock, onExpire, className }: { deadlineAt: string; clock: Clock; onExpire?: () => void; className?: string }) {
  const ms = useRemainingMs(deadlineAt, clock);
  const fired = useRef<string | null>(null);
  useEffect(() => {
    if (ms > 0 || !onExpire || fired.current === deadlineAt) return;
    fired.current = deadlineAt;
    onExpire();
  }, [ms, onExpire, deadlineAt]);
  return (
    <span
      role="timer"
      aria-label="Thời gian còn lại"
      className={cn("rounded px-2 py-0.5 font-mono text-sm tabular-nums", ms <= 5000 ? "bg-red-600 text-white" : "bg-black/60 text-white", className)}
    >
      {formatMmSs(ms)}
    </span>
  );
}
