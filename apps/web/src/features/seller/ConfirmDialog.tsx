import { useEffect, useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Button } from "@/components/ui/button";

/**
 * A small modal that asks the seller before something that cannot be undone. Focus starts on the safe button
 * (`cancelLabel`); Esc, a click outside and that button all call `onCancel`. Only `confirmLabel` calls `onConfirm`.
 * Portaled to <body> so it sits above the sticky decision bar.
 */
export function ConfirmDialog({
  title,
  children,
  confirmLabel,
  cancelLabel,
  onConfirm,
  onCancel,
}: {
  title: string;
  children: ReactNode;
  confirmLabel: string;
  cancelLabel: string;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const titleId = useId();
  const box = useRef<HTMLDivElement>(null);
  // What had focus when the dialog opened (autoFocus moves it at once), so closing can give it back.
  const opener = useRef(document.activeElement instanceof HTMLElement ? document.activeElement : null);
  // The listeners below are set once; they call the newest `onCancel` without being set again on every render.
  const cancel = useRef(onCancel);
  useEffect(() => {
    cancel.current = onCancel;
  });

  useEffect(() => {
    const back = opener.current;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      e.preventDefault();
      cancel.current();
    };
    // aria-modal alone does not hold focus: when it lands outside the box (Tab), bring it back to the safe button.
    const onFocusIn = (e: FocusEvent) => {
      if (box.current && e.target instanceof Node && !box.current.contains(e.target)) box.current.querySelector<HTMLButtonElement>("[data-cancel]")?.focus();
    };
    document.addEventListener("keydown", onKey, true);
    document.addEventListener("focusin", onFocusIn);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      document.removeEventListener("focusin", onFocusIn);
      if (back?.isConnected) back.focus();
    };
  }, []);

  return createPortal(
    <div
      className="fixed inset-0 z-[70] flex items-end justify-center bg-slate-950/50 p-4 sm:items-center"
      onClick={(e) => e.target === e.currentTarget && onCancel()}
    >
      <div
        ref={box}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="animate-fade-in flex max-h-[85dvh] w-full max-w-md flex-col gap-3 overflow-y-auto rounded-2xl border border-slate-200 bg-white p-4 shadow-xl sm:p-5 dark:border-slate-700 dark:bg-slate-900"
      >
        <h2 id={titleId} className="text-base font-semibold text-slate-900 dark:text-white">
          {title}
        </h2>
        {children}
        <div className="flex justify-end gap-2">
          <Button data-cancel variant="outline" autoFocus onClick={onCancel}>
            {cancelLabel}
          </Button>
          <Button onClick={onConfirm}>{confirmLabel}</Button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
