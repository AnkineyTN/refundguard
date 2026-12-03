import { useId } from "react";
import { Input, Label } from "@/components/ui/form";

export const NOT_FOUND_VI = "Không tìm thấy";

/** Quick-search field at the head of a seller list (task G1): a labelled `type="search"` input, full width. */
export function SearchBox({ value, onChange, placeholder }: { value: string; onChange: (v: string) => void; placeholder: string }) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1">
      <Label htmlFor={id} className="sr-only">
        {placeholder}
      </Label>
      <Input id={id} type="search" autoComplete="off" value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
    </div>
  );
}
