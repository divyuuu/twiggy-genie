import { LoaderCircle } from "lucide-react";
import * as m from "motion/react-m";
import { DishPhoto } from "@/components/dish-photo";
import { Button } from "@/components/ui/button";
import { VegMark } from "@/components/veg-mark";
import { minutes, rupees } from "@/lib/format";
import type { Address, Preview } from "@/lib/types";

export type BillState = "open" | "waiting" | "closed";

type Props = {
  preview: Preview;
  state: BillState;
  onConfirm?: () => void;
  /** Asks Genie for a new preview when this one is out of date. */
  onRefresh?: () => void;
};

/** The preview, as a paper bill. Confirm works only while the server is waiting for this one. */
export function Bill({ preview, state, onConfirm, onRefresh }: Props) {
  const { restaurant, items, total, max_total, eta, address, approvals_required } = preview;
  return (
    <m.section
      aria-label="Order preview"
      initial={{ opacity: 0, y: -28, scaleY: 0.9 }}
      animate={{ opacity: 1, y: 0, scaleY: 1 }}
      transition={{ type: "spring", stiffness: 210, damping: 22 }}
      className="paper w-full max-w-md origin-top rounded-t-md px-5 pt-6 pb-9 sm:px-7"
    >
      <h3 className="type-wide text-2xl leading-tight">{restaurant?.name}</h3>
      <p className="mt-1 text-paper-soft">
        To {addressLine(address)}
        {eta && `, in about ${minutes(eta.eta_minutes)}`}
      </p>

      <ul className="mt-5 space-y-3 border-t border-dashed border-paper-line pt-5">
        {items.map((item) => (
          <li key={item.dish_id} className="flex items-center gap-3">
            <DishPhoto name={item.name} />
            <span className="min-w-0 flex-1 leading-snug">
              <VegMark type={item.veg_type} className="mr-1.5 -translate-y-px" />
              {item.name}
              <span className="block text-paper-soft tabular-nums">
                {item.quantity} × {rupees(item.unit_price)}
              </span>
            </span>
            <span className="tabular-nums">{rupees(item.line_total)}</span>
          </li>
        ))}
      </ul>

      <div className="mt-5 flex items-baseline justify-between border-t border-dashed border-paper-line pt-4">
        <span className="text-lg">Total</span>
        <span className="type-wide text-3xl tabular-nums">{rupees(total)}</span>
      </div>
      {max_total !== null && (
        <p className="text-right text-paper-soft">Your limit is {rupees(max_total)}</p>
      )}
      {state !== "closed" && approvals_required.length > 0 && (
        <p className="mt-3">
          {approvals_required.includes("over_budget")
            ? "This is above your budget, so Genie will ask you once more."
            : "This is a large order, so Genie will ask you once more."}
        </p>
      )}

      {state === "closed" ? (
        <div className="mt-5">
          <p>This preview is closed, so it cannot be ordered.</p>
          {onRefresh && (
            <Button variant="paperOutline" className="mt-3 w-full" onClick={onRefresh}>
              Show me a new one
            </Button>
          )}
        </div>
      ) : (
        <>
          <Button
            variant="paper"
            size="lg"
            className="mt-5 w-full"
            disabled={state === "waiting"}
            onClick={onConfirm}
          >
            {state === "waiting" && <LoaderCircle className="animate-spin" />}
            Confirm and order
          </Button>
          <p className="mt-3 text-center text-paper-soft">
            Or type what you want to change.
          </p>
        </>
      )}
    </m.section>
  );
}

export function addressLine({ address, area, city }: Address): string {
  return [address, area, city].filter(Boolean).join(", ");
}
