import type { ComponentProps } from "react";
import { cn } from "../lib/cn";

type Props = ComponentProps<"textarea"> & {
  label: string;
};

export const Textarea = ({ label, className, ...props }: Props) => (
  <label className="block">
    <span className="mb-[6px] block text-base">{label}</span>
    <textarea
      {...props}
      className={cn("ui-input h-auto min-h-28 resize-y py-3", className)}
    />
  </label>
);
