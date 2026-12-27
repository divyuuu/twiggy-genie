"use client";

import { useEffect, useState } from "react";
import { follow, get } from "@/lib/api";
import type { Order } from "@/lib/types";

const POLL_MS = 5_000;

export const isOver = (order: Order) => order.status === "DELIVERED" || order.status === "CANCELLED";

/** The order as it is now. A card in the chat is only how it was when Genie showed it. */
export function useOrder(snapshot: Order, isLive: boolean) {
  const [order, setOrder] = useState(snapshot);
  const id = order.order_id;
  const isWatching = isLive && !isOver(order);

  useEffect(() => {
    if (!isWatching) return;
    const stop = new AbortController();
    void watch(id, stop.signal, setOrder);
    return () => stop.abort(); // The card is gone, or the order is over.
  }, [id, isWatching]);

  return [order, setOrder] as const;
}

/** The server pushes every change. If that does not work, ask every few seconds instead. */
async function watch(id: string, signal: AbortSignal, show: (order: Order) => void) {
  try {
    for await (const event of follow(`/api/orders/${id}/events`, signal)) {
      if (signal.aborted) return;
      if (event.name !== "order") continue;
      show(event.data);
      if (isOver(event.data)) return;
    }
  } catch {
    // Refused, broken or silent. Asking still works, or fails in the same way as before.
  }
  while (!signal.aborted) {
    const latest = await get<Order>(`/api/orders/${id}`, signal).catch(() => null);
    if (signal.aborted) return;
    if (latest) show(latest);
    if (latest && isOver(latest)) return;
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
}
