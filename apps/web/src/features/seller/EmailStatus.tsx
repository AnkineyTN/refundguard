import type { DecisionEmailView } from "@refundguard/contracts/types";
import { Mail } from "lucide-react";
import { cn } from "@/lib/utils";

const FAILED_VI = "Chưa gửi được email";

/**
 * What the seller reads for each state (docs/10-web-guide.md §4.4, E1). not_sent shows its error_vi alone. A failed
 * email says "Chưa gửi được email" and then why, but the server's SMTP sentence already starts that way
 * ("Chưa gửi được email. Nội dung vẫn lưu ở đây."), while the rate-limit one does not ("Đã chạm giới hạn email hôm nay."):
 * the words are added only when error_vi lacks them.
 */
export function summaryOf(email: DecisionEmailView): string {
  switch (email.status) {
    case "sent":
      return "Đã gửi email";
    case "pending":
      return "Đang gửi email";
    case "failed":
      if (!email.error_vi) return FAILED_VI;
      return email.error_vi.startsWith(FAILED_VI) ? email.error_vi : `${FAILED_VI}. ${email.error_vi}`;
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

/** The server writes one paragraph per line, starting with the product name then " (số lượng …)" or ":". */
const isParagraphOf = (paragraph: string, productName: string) => {
  const name = productName.split(/\s+/).filter(Boolean).join(" ");
  return paragraph.startsWith(`${name} (`) || paragraph.startsWith(`${name}:`);
};

/**
 * (E1) State of the newest decision email that holds this line, from RequestDetail.emails. Opening it shows the
 * subject and text the server wrote (read only): when it did not go out, the seller can still send it by hand.
 * One email covers every line of a decision round, so a shared email says so and marks this line's paragraph.
 */
export function EmailStatus({ email, itemId, productName }: { email: DecisionEmailView; itemId: string; productName: string }) {
  const shared = email.item_ids.length > 1;
  const paragraphs = email.body_text.split("\n\n");
  return (
    <details className={cn("rounded-xl border px-3 py-2 text-sm", TONE[email.status])} data-testid={`email-status-${itemId}`}>
      <summary className="flex cursor-pointer items-center gap-1.5 font-medium">
        <Mail className="size-3.5 shrink-0" aria-hidden />
        <span>{summaryOf(email)}</span>
        {shared && (
          <span className="font-normal opacity-80" data-testid="email-shared">
            (chung cho {email.item_ids.length} sản phẩm)
          </span>
        )}
      </summary>
      <div className="mt-2 flex flex-col gap-1 rounded-lg border border-slate-200/80 bg-white/80 p-2.5 text-slate-700 dark:border-slate-700 dark:bg-slate-950/60 dark:text-slate-300">
        <p className="font-semibold text-slate-900 dark:text-slate-100">{email.subject}</p>
        <p className="whitespace-pre-wrap" data-testid="email-body">
          {paragraphs.map((text, n) => {
            const own = shared && isParagraphOf(text, productName);
            return (
              <span key={n}>
                {n > 0 && "\n\n"}
                <span
                  className={cn(
                    own && "-mx-1 rounded bg-amber-100 px-1 font-medium text-slate-900 box-decoration-clone dark:bg-amber-500/20 dark:text-amber-100",
                    shared && !own && "text-slate-500 dark:text-slate-400",
                  )}
                  data-testid={own ? "email-own-paragraph" : undefined}
                >
                  {text}
                </span>
              </span>
            );
          })}
        </p>
      </div>
    </details>
  );
}
