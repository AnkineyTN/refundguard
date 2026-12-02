import { useEffect, useRef, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { Button } from "@/components/ui/button";

/** One line of what the agent wants to do, as the seller reads it. */
export interface ConfirmLine {
  primary: string;
  secondary?: string;
  /** Bold tag next to the line, e.g. "Nghi giả". */
  badge?: string;
  hint?: string;
}

export interface ConfirmRequest {
  title: string;
  lines: ConfirmLine[];
  footer?: string;
}

/** `busy`: another dialog is still open, so this one is not shown. */
export type ConfirmResult = "approved" | "cancelled" | "busy";

interface Pending {
  request: ConfirmRequest;
  /** What had focus before the dialog opened (autoFocus moves it), so closing can give it back. */
  opener: HTMLElement | null;
  settle: (result: ConfirmResult) => void;
}

// One dialog at a time (docs/17 section 3), so one slot is enough.
let pending: Pending | null = null;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

/**
 * Asks the seller. The agent has no way to answer for them: only a click on "Đồng ý gửi" gives `approved`. Esc, a click
 * outside, "Hủy" and an aborted `signal` all give `cancelled`.
 */
export function requestConfirm(request: ConfirmRequest, signal?: AbortSignal): Promise<ConfirmResult> {
  if (pending) return Promise.resolve("busy");
  if (signal?.aborted) return Promise.resolve("cancelled");
  return new Promise((resolve) => {
    const onAbort = () => entry.settle("cancelled");
    const entry: Pending = {
      request,
      opener: document.activeElement instanceof HTMLElement ? document.activeElement : null,
      settle: (result) => {
        if (pending !== entry) return;
        signal?.removeEventListener("abort", onAbort);
        pending = null;
        emit();
        resolve(result);
      },
    };
    pending = entry;
    signal?.addEventListener("abort", onAbort, { once: true });
    emit();
  });
}

/** True while a dialog is open: a tool checks it before it moves the page or loads anything. */
export function isConfirmPending(): boolean {
  return pending !== null;
}

/** Closes the open dialog as "Hủy": the tools were removed (sign-out, left /seller) while it was open. */
export function cancelPendingConfirm(): void {
  pending?.settle("cancelled");
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};
const snapshot = () => pending;

/**
 * Renders the open dialog, portaled to <body> like the assistant drawer, so it sits above the sticky header. Mounted
 * once, in SellerLayout.
 */
export function ConfirmHost() {
  const current = useSyncExternalStore(subscribe, snapshot, snapshot);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!current) return;
    // Capture phase, and stopped there: one Esc closes the dialog only, not the assistant drawer under it.
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      e.preventDefault();
      current.settle("cancelled");
    };
    // aria-modal alone does not hold focus: when it lands outside the box (Tab), bring it back to "Hủy".
    const onFocusIn = (e: FocusEvent) => {
      if (box.current && e.target instanceof Node && !box.current.contains(e.target)) box.current.querySelector<HTMLButtonElement>("[data-cancel]")?.focus();
    };
    document.addEventListener("keydown", onKey, true);
    document.addEventListener("focusin", onFocusIn);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      document.removeEventListener("focusin", onFocusIn);
      if (current.opener?.isConnected) current.opener.focus();
    };
  }, [current]);

  if (!current) return null;
  const { request } = current;
  return createPortal(
    <div
      className="fixed inset-0 z-[70] flex items-end justify-center bg-slate-950/50 p-4 sm:items-center"
      onClick={(e) => e.target === e.currentTarget && current.settle("cancelled")}
    >
      <div
        ref={box}
        role="dialog"
        aria-modal="true"
        aria-labelledby="webmcp-confirm-title"
        className="animate-fade-in flex max-h-[85dvh] w-full max-w-md flex-col gap-3 overflow-y-auto rounded-2xl border border-slate-200 bg-white p-4 shadow-xl sm:p-5 dark:border-slate-700 dark:bg-slate-900"
      >
        <h2 id="webmcp-confirm-title" className="text-base font-semibold text-slate-900 dark:text-white">
          {request.title}
        </h2>
        <ul className="flex flex-col gap-2">
          {request.lines.map((line, i) => (
            <li key={i} className="rounded-xl bg-slate-50 px-3 py-2 text-sm text-slate-800 dark:bg-slate-800/70 dark:text-slate-200">
              <p className="font-medium">
                {line.primary}
                {line.badge && <strong className="ml-2 rounded-md bg-rose-100 px-1.5 py-0.5 text-xs font-bold text-rose-700 dark:bg-rose-950 dark:text-rose-300">{line.badge}</strong>}
              </p>
              {line.secondary && <p className="mt-0.5 text-slate-700 dark:text-slate-300">{line.secondary}</p>}
              {line.hint && <p className="mt-1 text-xs font-medium text-indigo-700 dark:text-indigo-300">{line.hint}</p>}
            </li>
          ))}
        </ul>
        {request.footer && <p className="text-xs text-slate-600 dark:text-slate-400">{request.footer}</p>}
        <div className="flex justify-end gap-2">
          <Button data-cancel variant="outline" autoFocus onClick={() => current.settle("cancelled")}>
            Hủy
          </Button>
          <Button onClick={() => current.settle("approved")}>Đồng ý gửi</Button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
