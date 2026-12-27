"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, buttonVariants } from "@/components/ui/button";
import { messageOf, send, wakeUp } from "@/lib/api";
import { saveToken, useToken } from "@/lib/session";

/** The ready-made user of the demo. The server creates a fresh one, without a login. */
const DEMO = { diet: "veg", allergens: ["peanut"], city: "Bengaluru", budget: 500 };

export function DemoButton() {
  const token = useToken();
  const router = useRouter();
  const [isWorking, setIsWorking] = useState(false);
  const [problem, setProblem] = useState("");

  if (token && !isWorking) {
    return (
      <Link href="/genie" className={buttonVariants({ size: "lg" })}>
        Open Genie
      </Link>
    );
  }

  async function start() {
    setIsWorking(true);
    setProblem("");
    try {
      await wakeUp();
      const { token } = await send<{ token: string }>("POST", "/api/eval/token", DEMO);
      saveToken(token);
      router.push("/genie");
    } catch (error) {
      setProblem(messageOf(error));
      setIsWorking(false);
    }
  }

  return (
    <div>
      <Button size="lg" onClick={start} disabled={isWorking}>
        {isWorking ? "Setting the table" : "Try the demo"}
      </Button>
      {problem && (
        <p role="alert" className="mt-3 text-destructive">
          {problem}
        </p>
      )}
    </div>
  );
}
