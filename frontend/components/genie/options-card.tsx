import * as m from "motion/react-m";
import { DishPhoto } from "@/components/dish-photo";
import { VegMark } from "@/components/veg-mark";
import { minutes, rupees } from "@/lib/format";
import type { Choice, Option } from "@/lib/types";
import { cn } from "@/lib/utils";

type Props = {
  choice: Choice;
  state: "open" | "waiting" | "closed";
  onChoose: (dishId: string) => void;
};

/** One card for each restaurant. A tap adds that dish and shows the bill. Nothing is ordered. */
export function OptionsCard({ choice, state, onChoose }: Props) {
  const { options, quantity, cart_restaurant } = choice;
  return (
    <section aria-label="Options" className="max-w-md">
      <h3 className="type-wide text-2xl leading-tight">Which one would you like?</h3>
      {quantity > 1 && <p className="mt-1.5 text-muted-foreground">You asked for {quantity}.</p>}
      {cart_restaurant && (
        <p className="mt-1.5 text-muted-foreground">
          Your cart has dishes from {cart_restaurant.name}. Choosing another restaurant starts a new
          cart.
        </p>
      )}
      <ul className="mt-3 space-y-2.5">
        {options.map((option, index) => (
          <m.li
            key={option.dish_id}
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ type: "spring", stiffness: 260, damping: 26, delay: index * 0.06 }}
          >
            <button
              type="button"
              disabled={state !== "open"}
              onClick={() => onChoose(option.dish_id)}
              className={cn(
                "flex w-full items-center gap-3 rounded-2xl border bg-card p-2.5 text-left transition-colors sm:gap-4 sm:p-3",
                "enabled:cursor-pointer enabled:hover:border-primary disabled:opacity-60",
                option.recommended && "border-primary",
              )}
            >
              <DishPhoto name={option.name} className="size-16 text-2xl sm:size-20" />
              <Facts option={option} each={quantity > 1} />
            </button>
          </m.li>
        ))}
      </ul>
      {state === "closed" && (
        <p className="mt-3 text-muted-foreground">
          These options are closed. Tell me again what you would like.
        </p>
      )}
    </section>
  );
}

function Facts({ option, each }: { option: Option; each: boolean }) {
  return (
    <span className="min-w-0 flex-1 leading-snug">
      {option.recommended && (
        <span className="block text-sm font-semibold text-primary">
          Recommended: {option.reason?.toLowerCase()}
        </span>
      )}
      <span className="block sm:text-lg">
        {option.name} <VegMark type={option.veg_type} />
      </span>
      <span className="block text-sm text-muted-foreground sm:text-base">
        {option.restaurant.name}
      </span>
      <span className="mt-0.5 flex flex-wrap gap-x-3 text-sm tabular-nums sm:text-base">
        <span>
          {rupees(option.price)}
          {each && " each"}
        </span>
        <span>
          <span className="sr-only">Rated </span>★ {option.rating.toFixed(1)}
        </span>
        <span>{minutes(option.eta_minutes)}</span>
      </span>
    </span>
  );
}
