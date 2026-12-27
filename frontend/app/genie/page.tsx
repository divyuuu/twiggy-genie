import type { Metadata } from "next";
import { GenieScreen } from "@/components/genie/genie-screen";
import { RequireLogin } from "@/components/require-login";

export const metadata: Metadata = { title: "Genie" };

export default function GeniePage() {
  return (
    <RequireLogin>
      <GenieScreen />
    </RequireLogin>
  );
}
