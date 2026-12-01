import { cn } from "@/lib/utils";

const COLS = ["A", "B", "C", "D"] as const;
const ROWS = [1, 2, 3, 4] as const;

/** Image with the 4×4 grid of grid_cell (columns A–D left→right, rows 1–4 top→bottom); referenced cells light up. */
export function GridImage({ url, alt, highlightedCells = [], className }: { url: string; alt: string; highlightedCells?: string[]; className?: string }) {
  const lit = new Set(highlightedCells);
  return (
    <div className={cn("relative overflow-hidden rounded-xl border border-slate-200 bg-slate-100 shadow-xs dark:border-slate-700 dark:bg-slate-800", className)}>
      <img src={url} alt={alt} className="block h-full w-full object-cover" />
      <div className="pointer-events-none absolute inset-0 grid grid-cols-4 grid-rows-4">
        {ROWS.flatMap((r) =>
          COLS.map((c) => {
            const cell = `${c}${r}`;
            const on = lit.has(cell);
            return (
              <div
                key={cell}
                data-testid={`grid-cell-${cell}`}
                data-highlighted={on ? "true" : "false"}
                className={cn("border border-white/40 transition-colors", on && "border-2 border-amber-400 bg-amber-300/30")}
              >
                {on && <span className="m-0.5 inline-block rounded bg-amber-400 px-1 text-[10px] font-semibold text-amber-950 shadow-xs">{cell}</span>}
              </div>
            );
          }),
        )}
      </div>
    </div>
  );
}
