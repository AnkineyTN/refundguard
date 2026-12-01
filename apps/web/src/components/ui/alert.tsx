import type { HTMLAttributes } from "react";
import { cn } from "@/lib/utils";

const tones = {
  info: "border-sky-200 bg-sky-50/90 text-sky-900 dark:border-sky-800/70 dark:bg-sky-950/50 dark:text-sky-200",
  warning: "border-amber-200 bg-amber-50/90 text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/50 dark:text-amber-200",
  error: "border-rose-200 bg-rose-50/90 text-rose-900 dark:border-rose-800/70 dark:bg-rose-950/50 dark:text-rose-200",
  success: "border-emerald-200 bg-emerald-50/90 text-emerald-900 dark:border-emerald-800/70 dark:bg-emerald-950/50 dark:text-emerald-200",
};

export function Alert({ className, tone = "info", ...p }: HTMLAttributes<HTMLDivElement> & { tone?: keyof typeof tones }) {
  return <div role="alert" className={cn("animate-fade-in rounded-xl border px-3.5 py-2.5 text-sm shadow-2xs", tones[tone], className)} {...p} />;
}
