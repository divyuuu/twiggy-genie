"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import type { Notice } from "@/hooks/use-genie";

export function NoticeBar({ notice, onReload }: { notice: Notice; onReload: () => void }) {
  return (
    <div role="alert" className="flex items-center gap-3 rounded-2xl border bg-popover px-4 py-3">
      <p className="flex-1 leading-snug">
        {notice.text}
        {notice.retryAt !== undefined && <SecondsLeft until={notice.retryAt} />}
      </p>
      {notice.canReload && (
        <Button size="sm" variant="outline" onClick={onReload}>
          Try again
        </Button>
      )}
    </div>
  );
}

/** Counts down the last two minutes. Before that, the words of the server are enough. */
function SecondsLeft({ until }: { until: number }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const seconds = Math.max(0, Math.ceil((until - now) / 1000));
  if (seconds > 120) return null;
  return (
    <span aria-hidden className="ml-2 text-primary tabular-nums">
      {seconds} s left
    </span>
  );
}
