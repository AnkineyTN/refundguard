import { cn } from "@/lib/utils";

/** The quantity of an order line as its own tag ("SL: 3"), so it is never read as part of the product name. */
export function QuantityTag({ quantity, className }: { quantity: number; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center rounded-md bg-slate-100 px-1.5 py-0.5 text-xs font-medium text-slate-600 tabular-nums dark:bg-slate-800 dark:text-slate-300",
        className,
      )}
      title="Số lượng"
      data-testid="quantity-tag"
    >
      SL: {quantity}
    </span>
  );
}

/** Product name, then its quantity in a separate tag. */
export function LineName({ line, className }: { line: { product_name: string; quantity: number }; className?: string }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      <span className={className}>{line.product_name}</span>
      <QuantityTag quantity={line.quantity} />
    </span>
  );
}
