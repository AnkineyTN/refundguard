import { Bot, PanelRightClose, PanelRightOpen, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Outlet } from "react-router";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { AssistantPanel } from "./AssistantPanel";
import { useWide } from "./useWide";

/**
 * Parent of the two request pages (the inbox and the verdict page), so the chat is there and only there. On a wide
 * screen it is a column on the right that can be folded; below that, a button opens it as a drawer. The conversation
 * itself lives in AssistantProvider, so moving between pages keeps it.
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
      <div className="pb-20">
        <Outlet />
      </div>
      {!open && (
        <Button
          onClick={() => setOpen(true)}
          className="fixed right-3 bottom-14 z-20 rounded-full px-4 shadow-lg shadow-indigo-500/30"
          aria-haspopup="dialog"
        >
          <Bot className="size-4" aria-hidden />
          Hỏi trợ lý
        </Button>
      )}
      {open && (
        <div className="fixed inset-0 z-50 flex items-end bg-slate-950/40 backdrop-blur-xs sm:items-end sm:justify-end" onClick={() => setOpen(false)} data-testid="assistant-backdrop">
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Trợ lý"
            className="flex h-dvh w-full flex-col gap-2 bg-slate-100 p-2 sm:h-[85dvh] sm:max-w-md sm:rounded-t-2xl dark:bg-slate-950"
            onClick={(e) => e.stopPropagation()}
          >
            <Button variant="ghost" size="sm" onClick={() => setOpen(false)} aria-label="Đóng trợ lý" className="self-end">
              <X className="size-4" aria-hidden />
              Đóng
            </Button>
            <AssistantPanel className="flex-1" />
          </div>
        </div>
      )}
    </>
  );
}
