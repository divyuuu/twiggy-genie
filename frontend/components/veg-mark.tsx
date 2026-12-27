import { cn } from "@/lib/utils";

const MARKS: Record<string, { label: string; colour: string }> = {
  veg: { label: "Veg", colour: "text-[oklch(0.62_0.17_145)]" },
  egg: { label: "Contains egg", colour: "text-[oklch(0.7_0.14_75)]" },
  nonveg: { label: "Non-veg", colour: "text-[oklch(0.55_0.15_30)]" },
};

/** The mark every food packet in India carries: a dot for veg, a triangle for non-veg. */
export function VegMark({ type, className }: { type: string; className?: string }) {
  const mark = MARKS[type];
  if (!mark) return null;
  return (
    <svg
      role="img"
      aria-label={mark.label}
      viewBox="0 0 16 16"
      className={cn("inline size-3.5 shrink-0", mark.colour, className)}
    >
      <rect x="1" y="1" width="14" height="14" rx="1.5" fill="none" stroke="currentColor" strokeWidth="1.8" />
      {type === "nonveg" ? (
        <path d="M8 4.2 12 11.4H4z" fill="currentColor" />
      ) : (
        <circle cx="8" cy="8" r="3.4" fill="currentColor" />
      )}
    </svg>
  );
}
