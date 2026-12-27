import { Check, Minus } from "lucide-react";
import * as m from "motion/react-m";
import { DishPhoto } from "@/components/dish-photo";
import type { Step } from "@/lib/chat";
import { rupees } from "@/lib/format";
import { describeStep, dishesFound } from "@/lib/steps";
import { cn } from "@/lib/utils";

/** What Genie is doing, line by line, while it does it. */
export function Steps({ steps, showDishes }: { steps: Step[]; showDishes: boolean }) {
  return (
    <ul className="space-y-2">
      {steps.map((step) => (
        <m.li key={step.id} initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }}>
          <p className="flex items-start gap-2.5 text-muted-foreground">
            <Icon ok={step.ok} />
            <span className={cn(step.ok === undefined && "text-foreground")}>{describeStep(step)}</span>
          </p>
          {showDishes && <FoundDishes step={step} />}
        </m.li>
      ))}
    </ul>
  );
}

function Icon({ ok }: { ok?: boolean }) {
  const box = "mt-1 grid size-4 shrink-0 place-items-center";
  if (ok === undefined) {
    return (
      <span className={box}>
        <span className="size-2.5 animate-pulse rounded-full bg-primary" />
      </span>
    );
  }
  const Mark = ok ? Check : Minus;
  return (
    <span className={box}>
      <Mark aria-label={ok ? "Done:" : "Stopped:"} className="size-4" />
    </span>
  );
}

function FoundDishes({ step }: { step: Step }) {
  const dishes = dishesFound(step);
  if (!dishes.length) return null;
  return (
    <ul
      tabIndex={0}
      aria-label="Dishes found"
      className="-mx-4 mt-3 mb-4 flex gap-3 overflow-x-auto px-4 pb-1 [scrollbar-width:none]"
    >
      {dishes.map((dish) => (
        <li key={dish.id} className="w-28 shrink-0 text-sm leading-snug">
          <DishPhoto name={dish.name} className="mb-2 aspect-square h-auto w-28 text-3xl" />
          <span className="line-clamp-2 text-foreground">{dish.name}</span>
          <span className="block text-muted-foreground tabular-nums">
            {rupees(dish.price)}
          </span>
          <span className="block truncate text-muted-foreground">{dish.restaurant}</span>
        </li>
      ))}
    </ul>
  );
}
