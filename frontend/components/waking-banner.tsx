"use client";

import { AnimatePresence } from "motion/react";
import * as m from "motion/react-m";
import { useIsWaking } from "@/lib/api";

/** The server sleeps when nobody uses it. Say so, instead of showing a frozen screen. */
export function WakingBanner() {
  const isWaking = useIsWaking();
  return (
    <div role="status" className="pointer-events-none fixed inset-x-0 top-3 z-50 flex justify-center px-4">
      <AnimatePresence>
        {isWaking && (
          <m.p
            initial={{ y: -60, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            exit={{ y: -60, opacity: 0 }}
            className="flex items-center gap-3 rounded-2xl border bg-popover px-4 py-2.5 shadow-2xl"
          >
            <span className="size-2.5 shrink-0 animate-pulse rounded-full bg-primary" />
            Waking the kitchen up. The first request can take a minute.
          </m.p>
        )}
      </AnimatePresence>
    </div>
  );
}
