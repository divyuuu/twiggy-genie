import Image from "next/image";
import { baseName, photoOf } from "@/lib/dishes";
import { cn } from "@/lib/utils";

const TILES = [
  "bg-[oklch(0.45_0.11_45)]",
  "bg-[oklch(0.42_0.09_75)]",
  "bg-[oklch(0.4_0.08_125)]",
  "bg-[oklch(0.4_0.1_25)]",
  "bg-[oklch(0.38_0.05_60)]",
];

/** A photo of the dish, or a coloured tile with its initials. The name is always next to it. */
export function DishPhoto({ name, className }: { name: string; className?: string }) {
  const photo = photoOf(name);
  const box = cn("size-12 shrink-0 rounded-xl object-cover", className);
  if (photo) {
    return (
      <Image src={photo.file} alt="" width={320} height={320} unoptimized className={box} />
    );
  }
  const words = baseName(name).split(" ");
  const initials = words.slice(0, 2).map((word) => word.charAt(0)).join("");
  const letters = [...baseName(name)].reduce((sum, letter) => sum + letter.charCodeAt(0), 0);
  return (
    <span
      aria-hidden
      className={cn(box, "type-narrow grid place-items-center text-lg text-white/90", TILES[letters % TILES.length])}
    >
      {initials}
    </span>
  );
}
