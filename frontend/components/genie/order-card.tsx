"use client";

import * as m from "motion/react-m";
import { useState } from "react";
import { AskTwice } from "@/components/ask-twice";
import { addressLine } from "@/components/genie/bill";
import { Button } from "@/components/ui/button";
import { useOrder } from "@/hooks/use-order";
import { messageOf, send } from "@/lib/api";
import { minutes, rupees } from "@/lib/format";
import type { Order, OrderStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

const STAGES: { status: OrderStatus; name: string; now: string }[] = [
  { status: "PLACED", name: "Placed", now: "Waiting for the restaurant" },
  { status: "ACCEPTED", name: "Accepted", now: "The restaurant said yes" },
  { status: "PREPARING", name: "Preparing", now: "Your food is being cooked" },
  { status: "OUT_FOR_DELIVERY", name: "On its way", now: "Your food is on its way" },
  { status: "DELIVERED", name: "Delivered", now: "Enjoy your meal" },
];

/** Tracks one order. Only the newest card of an order is live, so it is not tracked twice. */
export function OrderCard({ snapshot, isLive }: { snapshot: Order; isLive: boolean }) {
  const [order, setOrder] = useOrder(snapshot, isLive);
  const [problem, setProblem] = useState("");
  const isCancelled = order.status === "CANCELLED";
  const reached = STAGES.findIndex((stage) => stage.status === order.status);

  if (!isLive) {
    return (
      <p className="text-muted-foreground">
        Your order from {order.restaurant.name}. Its latest status is further down.
      </p>
    );
  }

  async function cancel() {
    setProblem("");
    try {
      setOrder(await send<Order>("POST", `/api/orders/${order.order_id}/cancel`));
    } catch (error) {
      setProblem(messageOf(error)); // For example, the kitchen has started by now.
    }
  }

  return (
    <m.section
      aria-label={`Order from ${order.restaurant.name}`}
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      className="w-full max-w-md rounded-xl bg-card p-5 sm:p-6"
    >
      <div role="status">
        <h3 className="type-wide text-3xl leading-none">
          {isCancelled ? "Cancelled" : STAGES[reached].name}
        </h3>
        <p className="mt-2 text-muted-foreground">
          {isCancelled ? "Nothing will be delivered." : STAGES[reached].now}
        </p>
      </div>

      {!isCancelled && (
        <ol className="mt-5 grid grid-cols-5 gap-1.5">
          {STAGES.map((stage, index) => (
            <li key={stage.status} aria-current={index === reached ? "step" : undefined}>
              <span className="block h-2 overflow-hidden rounded-full bg-secondary">
                <m.span
                  className="block h-full origin-left rounded-full bg-primary"
                  initial={false}
                  animate={{ scaleX: index <= reached ? 1 : 0 }}
                  transition={{ type: "spring", stiffness: 90, damping: 20 }}
                />
              </span>
              <span
                className={cn(
                  "mt-1.5 hidden text-sm leading-tight sm:block",
                  index === reached ? "text-foreground" : "text-muted-foreground",
                )}
              >
                {stage.name}
                {index < reached && <span className="sr-only"> (done)</span>}
              </span>
            </li>
          ))}
        </ol>
      )}

      <p className="mt-5 border-t pt-4 leading-snug">
        {order.items.map((item) => `${item.quantity} × ${item.name}`).join(", ")}
      </p>
      <dl className="mt-2 space-y-1">
        <Row name="From">{order.restaurant.name}</Row>
        <Row name="To">{addressLine(order.address)}</Row>
        <Row name="Total">{rupees(order.total)}</Row>
        {!isCancelled && <Row name="Delivery time">about {minutes(order.eta_minutes)}</Row>}
      </dl>
      {!isCancelled && (
        <p className="mt-3 text-sm text-muted-foreground">
          This is a demo, so the steps go faster than a real delivery.
        </p>
      )}

      {order.can_cancel && (
        <div className="mt-4">
          <AskTwice question="Cancel this order?" yes="Yes, cancel it" no="Keep it" onYes={cancel}>
            {(ask) => (
              <Button variant="outline" onClick={ask}>
                Cancel order
              </Button>
            )}
          </AskTwice>
        </div>
      )}
      {problem && (
        <p role="alert" className="mt-3 text-destructive">
          {problem}
        </p>
      )}
    </m.section>
  );
}

function Row({ name, children }: { name: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="text-muted-foreground">{name}</dt>
      <dd className="text-right tabular-nums">{children}</dd>
    </div>
  );
}
