import * as m from "motion/react-m";
import { Button } from "@/components/ui/button";
import { rupees } from "@/lib/format";
import type { ApprovalNeeded } from "@/lib/types";

type Props = {
  needed: ApprovalNeeded;
  state: "open" | "waiting" | "closed";
  onConfirm: () => void;
};

/** The second question, for an order above the budget or a large one. Nothing is ordered yet. */
export function ApprovalCard({ needed, state, onConfirm }: Props) {
  const { approvals, total, budget } = needed;
  const reasons = [
    approvals.includes("over_budget") && `above your budget of ${rupees(budget ?? 0)}`,
    approvals.includes("high_value") && "a large order",
  ].filter(Boolean);
  return (
    <m.section
      aria-label="Second approval"
      initial={{ opacity: 0, scale: 0.94 }}
      animate={{ opacity: 1, scale: 1 }}
      className="w-full max-w-md rounded-xl border-2 border-primary p-5 sm:p-6"
    >
      <h3 className="type-wide text-2xl leading-tight">Not ordered yet</h3>
      <p className="mt-2 text-lg leading-snug">
        {rupees(total)} is {reasons.join(" and ")}. Do you still want it?
      </p>
      {state === "closed" ? (
        <p className="mt-4 text-muted-foreground">This question is closed.</p>
      ) : (
        <Button size="lg" className="mt-5 w-full" disabled={state === "waiting"} onClick={onConfirm}>
          Yes, order for {rupees(total)}
        </Button>
      )}
    </m.section>
  );
}
