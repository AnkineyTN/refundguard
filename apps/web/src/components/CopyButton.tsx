import { Check, Copy } from "lucide-react";
import { useState } from "react";
import { Button, type ButtonProps } from "./ui/button";

export function CopyButton({ text, children = "Sao chép", ...props }: { text: string } & ButtonProps) {
  const [done, setDone] = useState(false);
  return (
    <Button
      variant="outline"
      size="sm"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
        } catch {
          window.prompt("Sao chép link:", text);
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
