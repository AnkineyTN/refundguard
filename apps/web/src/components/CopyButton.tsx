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
      {done ? "Đã chép" : children}
    </Button>
  );
}
