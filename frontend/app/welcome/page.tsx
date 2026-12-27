import type { Metadata } from "next";
import { Onboarding } from "@/components/onboarding";
import { RequireLogin } from "@/components/require-login";

export const metadata: Metadata = { title: "Set up" };

export default function WelcomePage() {
  return (
    <RequireLogin>
      <Onboarding />
    </RequireLogin>
  );
}
