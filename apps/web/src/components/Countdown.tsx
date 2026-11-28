import { useEffect, useState } from "react";
import { formatMmSs, remainingMs, type Clock } from "@/lib/time";
import { cn } from "@/lib/utils";

/** Cosmetic only: the server decides lateness. Never blocks capture. */
export function Countdown({ deadlineAt, clock }: { deadlineAt: string; clock: Clock }) {
  const [ms, setMs] = useState(() => remainingMs(deadlineAt, clock));
  useEffect(() => {
    const id = setInterval(() => setMs(remainingMs(deadlineAt, clock)), 250);
    setMs(remainingMs(deadlineAt, clock));
    return () => clearInterval(id);
  }, [deadlineAt, clock]);
  return (
    <span
      role="timer"
      aria-label="Thời gian còn lại"
      className={cn("rounded px-2 py-0.5 font-mono text-sm tabular-nums", ms <= 5000 ? "bg-red-600 text-white" : "bg-black/60 text-white")}
    >
      {formatMmSs(ms)}
    </span>
  );
}
