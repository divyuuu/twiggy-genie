"use client";

import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";

type Props = {
  question: string;
  yes: string;
  no: string;
  onYes: () => Promise<void>;
  /** The first button. Pressing it only shows the question. */
  children: (ask: () => void) => React.ReactNode;
};

/** For things that a stray tap must not do, such as forgetting an allergy. */
export function AskTwice({ question, yes, no, onYes, children }: Props) {
  const [isAsking, setIsAsking] = useState(false);
  const [isWorking, setIsWorking] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const wasAsking = useRef(false);

  useEffect(() => {
    // Back to the first button, so that keyboard users do not lose their place.
    if (wasAsking.current && !isAsking) box.current?.querySelector("button")?.focus();
    wasAsking.current = isAsking;
  }, [isAsking]);

  if (!isAsking) return <div ref={box}>{children(() => setIsAsking(true))}</div>;

  async function confirm() {
    setIsWorking(true);
    await onYes();
    setIsWorking(false);
    setIsAsking(false);
  }

  return (
    <div role="group" aria-label={question} className="rounded-xl border p-3">
      <p className="mb-2.5 leading-snug">{question}</p>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" disabled={isWorking} onClick={confirm}>
          {yes}
        </Button>
        <Button size="sm" variant="ghost" autoFocus onClick={() => setIsAsking(false)}>
          {no}
        </Button>
      </div>
    </div>
  );
}
