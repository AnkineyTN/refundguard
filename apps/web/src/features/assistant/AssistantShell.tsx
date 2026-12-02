import { Bot, PanelRightClose, PanelRightOpen, X } from "lucide-react";
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { Outlet } from "react-router";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { AssistantPanel } from "./AssistantPanel";
import { useWide } from "./useWide";

/**
 * Parent of the two request pages (the inbox and the verdict page), so the chat is there and only there. On a wide
 * screen it is a column on the right that can be folded; below that, a button opens it as a drawer. The conversation
 * itself lives in AssistantProvider, so moving between pages keeps it.
 *
 * Below the wide layout the button is a row that sticks under the page header (`--header-h` of index.css, which the
 * header also uses for its own height, so the two cannot drift apart), not a floating one: a floating button always sat on something (the sticky "Gửi quyết định" bar of the verdict page,
 * whose height changes, the mock banner and dev panel), while a row at the top is always in reach and covers nothing.
 * The drawer is portaled to
 * <body>: inside the page it is not fixed to the screen (the page fades in with a transform that stays on it, a
 * containing block for `position: fixed`) and <main> is a stacking context below the sticky header, which covered the
 * close button on a phone.
 */
export default function AssistantShell() {
  const wide = useWide();
  const [folded, setFolded] = useState(false);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  if (wide) {
    return (
      <div className={cn("grid items-start gap-5", folded ? "grid-cols-[minmax(0,1fr)_auto]" : "grid-cols-[minmax(0,1fr)_22.5rem] 2xl:grid-cols-[minmax(0,1fr)_25rem]")}>
        <div className="min-w-0">
          <Outlet />
        </div>
        <aside className="sticky top-20 flex h-[calc(100dvh-6.5rem)] min-h-0 flex-col" aria-label="Trợ lý" data-testid="assistant-column">
          {folded ? (
            <Button variant="outline" size="sm" onClick={() => setFolded(false)} aria-label="Mở trợ lý" className="self-end">
              <PanelRightOpen className="size-4" aria-hidden />
              Trợ lý
            </Button>
          ) : (
            <>
              <Button variant="ghost" size="sm" onClick={() => setFolded(true)} aria-label="Thu gọn trợ lý" className="mb-1 self-end text-slate-500 dark:text-slate-400">
                <PanelRightClose className="size-4" aria-hidden />
                Thu gọn
              </Button>
              <AssistantPanel className="flex-1" />
            </>
          )}
        </aside>
      </div>
    );
  }

  return (
    <>
      <div className="flex flex-col gap-4">
        <div
          className="sticky top-[var(--header-h)] z-20 -mx-3 border-b border-slate-200/70 bg-white/85 px-3 py-2 backdrop-blur-md sm:-mx-4 sm:px-4 dark:border-slate-800 dark:bg-slate-900/85"
          data-testid="assistant-bar"
        >
          <Button
            variant="outline"
            onClick={() => setOpen(true)}
            className="w-full justify-start gap-2 border-indigo-200 bg-indigo-50/70 text-indigo-700 hover:bg-indigo-100 dark:border-indigo-800/70 dark:bg-indigo-950/40 dark:text-indigo-300 dark:hover:bg-indigo-900/50"
            aria-haspopup="dialog"
          >
            <Bot className="size-4" aria-hidden />
            Hỏi trợ lý
          </Button>
        </div>
        <Outlet />
      </div>
      {open &&
        createPortal(
          <div className="fixed inset-0 z-[60] flex items-end bg-slate-950/40 backdrop-blur-xs sm:justify-end" onClick={() => setOpen(false)} data-testid="assistant-backdrop">
            <div
              role="dialog"
              aria-modal="true"
              aria-label="Trợ lý"
              className="flex h-dvh w-full min-w-0 flex-col gap-2 overflow-hidden bg-slate-100 p-2 pt-[max(0.5rem,env(safe-area-inset-top))] pb-[max(0.5rem,env(safe-area-inset-bottom))] sm:h-[85dvh] sm:max-w-md sm:rounded-t-2xl dark:bg-slate-950"
              onClick={(e) => {
                e.stopPropagation(); // a click inside is not a click on the backdrop
                // A plain click on a link of the chat (a cited request id) goes to that page, and the drawer would stay
                // over it: close it. A modified click (new tab, new window) leaves the page where it is.
                const plain = e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey;
                if (plain && e.target instanceof Element && e.target.closest("a[href]")) setOpen(false);
              }}
            >
              <Button variant="ghost" size="sm" onClick={() => setOpen(false)} aria-label="Đóng trợ lý" className="shrink-0 self-end">
                <X className="size-4" aria-hidden />
                Đóng
              </Button>
              <AssistantPanel className="min-h-0 flex-1" />
            </div>
          </div>,
          document.body,
        )}
    </>
  );
}
