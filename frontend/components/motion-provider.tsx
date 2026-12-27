"use client";

import { domAnimation, LazyMotion, MotionConfig } from "motion/react";

/** One spring for the whole app. With "reduce motion" on, things fade and nothing moves. */
export function MotionProvider({ children }: { children: React.ReactNode }) {
  return (
    <LazyMotion features={domAnimation} strict>
      <MotionConfig
        reducedMotion="user"
        transition={{ type: "spring", stiffness: 320, damping: 30 }}
      >
        {children}
      </MotionConfig>
    </LazyMotion>
  );
}
