"use client";

import { useEffect, useState } from "react";
import { get } from "@/lib/api";
import type { Order } from "@/lib/types";

const POLL_MS = 5_000;

export const isOver = (order: Order) => order.status === "DELIVERED" || order.status === "CANCELLED";

/** The order as it is now. A card in the chat is only how it was when Genie showed it. */
export function useOrder(snapshot: Order, isLive: boolean) {
  const [order, setOrder] = useState(snapshot);
  const [checks, setChecks] = useState(0);

  useEffect(() => {
    if (!isLive || isOver(order)) return;
    let isCurrent = true;
    const timer = setTimeout(
      async () => {
        const latest = await get<Order>(`/api/orders/${order.order_id}`).catch(() => null);
        if (!isCurrent) return;
        if (latest) setOrder(latest);
        setChecks((count) => count + 1); // Also after a failure, so it tries again.
      },
      checks === 0 ? 0 : POLL_MS,
    );
    return () => {
      isCurrent = false;
      clearTimeout(timer);
    };
  }, [order, isLive, checks]);

  return [order, setOrder] as const;
}
