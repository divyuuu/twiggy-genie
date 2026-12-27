import { cn } from "@/lib/utils";

/** The same look for text fields and lists of choices. 16 px text, or iPhones zoom in. */
export const fieldStyle =
  "h-13 w-full min-w-0 rounded-xl border border-input bg-card px-4 text-lg placeholder:text-muted-foreground aria-invalid:border-destructive";

export function Input({ className, ...props }: React.ComponentProps<"input">) {
  return <input className={cn(fieldStyle, className)} {...props} />;
}
