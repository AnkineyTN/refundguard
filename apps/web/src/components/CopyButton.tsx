import { Check, Copy } from "lucide-react";
import { useState } from "react";
import { Button, type ButtonProps } from "./ui/button";

/** `promptLabel` is the line of the window.prompt shown when the browser refuses to copy. */
export function CopyButton({ text, children = "Sao chép", promptLabel = "Sao chép link:", ...props }: { text: string; promptLabel?: string } & ButtonProps) {
  const [done, setDone] = useState(false);
  return (
    <Button
      variant="outline"
      size="sm"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
        } catch {
          window.prompt(promptLabel, text);
        }
        setDone(true);
        setTimeout(() => setDone(false), 2000);
      }}
      {...props}
    >
      {done ? <Check className="size-3.5 text-emerald-500" aria-hidden /> : <Copy className="size-3.5" aria-hidden />}
      {done ? "Đã chép" : children}
    </Button>
  );
}
