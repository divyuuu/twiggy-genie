"use client";

import { useEffect, useState } from "react";
import { get } from "@/lib/api";
import type { Profile } from "@/lib/types";

/** The saved profile, or null while it loads. onError gets every failure. */
export function useProfile(onError: (error: unknown) => void) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [handleError] = useState(() => onError);
  useEffect(() => {
    get<Profile>("/api/profile").then(setProfile, handleError);
  }, [handleError]);
  return [profile, setProfile] as const;
}
