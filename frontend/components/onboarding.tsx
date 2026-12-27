"use client";

import * as m from "motion/react-m";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Logo } from "@/components/logo";
import { AddressFields, DietFields, LimitFields } from "@/components/profile-fields";
import { Button } from "@/components/ui/button";
import { messageOf, send } from "@/lib/api";
import { NEW_PROFILE, type ProfileDraft, toRequest } from "@/lib/profile";
import type { Profile } from "@/lib/types";

const STEPS = [
  { title: "What do you eat?", Fields: DietFields },
  { title: "Anything to avoid?", Fields: LimitFields },
  { title: "Where should it go?", Fields: AddressFields },
];

/** Three questions, once, after signing up. Genie needs the answers before it can search. */
export function Onboarding() {
  const router = useRouter();
  const [draft, setDraft] = useState(NEW_PROFILE);
  const [step, setStep] = useState(0);
  const [problem, setProblem] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const { title, Fields } = STEPS[step];
  const isLast = step === STEPS.length - 1;

  useEffect(() => {
    // So that a screen reader reads the new question.
    if (step > 0) heading.current?.focus();
  }, [step]);

  async function next(event: React.FormEvent) {
    event.preventDefault(); // The browser has already checked the required fields.
    setProblem("");
    if (!isLast) {
      setStep(step + 1);
      return;
    }
    if (isSaving) return;
    setIsSaving(true);
    try {
      await send<Profile>("PUT", "/api/profile", toRequest(draft));
      router.replace("/genie");
    } catch (error) {
      setProblem(messageOf(error));
      setIsSaving(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-2xl flex-col px-5 py-6">
      <Logo />
      <form onSubmit={next} className="flex flex-1 flex-col pt-12 sm:pt-20">
        <p className="text-muted-foreground">
          Question {step + 1} of {STEPS.length}
        </p>
        <m.div key={step} initial={{ opacity: 0, x: 40 }} animate={{ opacity: 1, x: 0 }}>
          <h1
            ref={heading}
            tabIndex={-1}
            className="type-wide mt-2 mb-9 text-5xl leading-[0.95] outline-none sm:text-6xl"
          >
            {title}
          </h1>
          <Fields
            draft={draft}
            onChange={(change: Partial<ProfileDraft>) => setDraft((old) => ({ ...old, ...change }))}
          />
        </m.div>
        <p role="alert" className="my-4 min-h-6 text-destructive">
          {problem}
        </p>
        <div className="mt-auto flex gap-3 pb-4 sm:mt-6">
          {step > 0 && (
            <Button size="lg" variant="ghost" onClick={() => setStep(step - 1)}>
              Back
            </Button>
          )}
          <Button type="submit" size="lg" className="flex-1 sm:flex-none" disabled={isSaving}>
            {isSaving ? "Saving" : isLast ? "Meet Genie" : "Next"}
          </Button>
        </div>
      </form>
    </main>
  );
}
