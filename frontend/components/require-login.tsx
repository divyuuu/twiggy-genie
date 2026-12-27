"use client";

import { useRouter } from "next/navigation";
import { Fragment, useEffect } from "react";
import { useToken } from "@/lib/session";

/** Shows its children to a logged-in user. This is only for convenience: the server checks. */
export function RequireLogin({ children }: { children: React.ReactNode }) {
  const token = useToken();
  const router = useRouter();
  useEffect(() => {
    if (token === null) router.replace("/login");
  }, [token, router]);
  // The key starts the page again for another user, so nobody sees the chat of the last one.
  return token ? <Fragment key={token}>{children}</Fragment> : null;
}
