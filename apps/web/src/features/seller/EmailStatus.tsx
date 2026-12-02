import type { DecisionEmailView } from "@refundguard/contracts/types";
import { Mail } from "lucide-react";
import { cn } from "@/lib/utils";

/** What the seller reads for each state (docs/10-web-guide.md §4.4, E1). not_sent shows its error_vi alone. */
function summaryOf(email: DecisionEmailView): string {
  switch (email.status) {
    case "sent":
      return "Đã gửi email";
    case "pending":
      return "Đang gửi email";
    case "failed":
      return email.error_vi ? `Chưa gửi được email. ${email.error_vi}` : "Chưa gửi được email";
    case "not_sent":
      return email.error_vi ?? "Chế độ thử: email không được gửi.";
  }
}

const TONE: Record<DecisionEmailView["status"], string> = {
  sent: "border-emerald-200/80 bg-emerald-50/70 text-emerald-900 dark:border-emerald-900/50 dark:bg-emerald-950/40 dark:text-emerald-200",
  pending: "border-sky-200/80 bg-sky-50/70 text-sky-900 dark:border-sky-900/50 dark:bg-sky-950/40 dark:text-sky-200",
  failed: "border-rose-200/80 bg-rose-50/70 text-rose-900 dark:border-rose-900/50 dark:bg-rose-950/40 dark:text-rose-200",
  not_sent: "border-slate-200 bg-slate-50 text-slate-700 dark:border-slate-700 dark:bg-slate-900/60 dark:text-slate-300",
};

/**
 * (E1) State of the newest decision email that holds this line, from RequestDetail.emails. Opening it shows the
 * subject and text the server wrote (read only): when it did not go out, the seller can still send it by hand.
 */
export function EmailStatus({ email, itemId }: { email: DecisionEmailView; itemId: string }) {
  return (
    <details className={cn("rounded-xl border px-3 py-2 text-sm", TONE[email.status])} data-testid={`email-status-${itemId}`}>
      <summary className="flex cursor-pointer items-center gap-1.5 font-medium">
        <Mail className="size-3.5 shrink-0" aria-hidden />
        {summaryOf(email)}
      </summary>
      <div className="mt-2 flex flex-col gap-1 rounded-lg border border-slate-200/80 bg-white/80 p-2.5 text-slate-700 dark:border-slate-700 dark:bg-slate-950/60 dark:text-slate-300">
        <p className="font-semibold text-slate-900 dark:text-slate-100">{email.subject}</p>
        <p className="whitespace-pre-wrap" data-testid="email-body">
          {email.body_text}
        </p>
      </div>
    </details>
  );
}
