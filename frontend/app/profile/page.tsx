import type { Metadata } from "next";
import { ProfileScreen } from "@/components/profile-screen";
import { RequireLogin } from "@/components/require-login";

export const metadata: Metadata = { title: "Your profile" };

export default function ProfilePage() {
  return (
    <RequireLogin>
      <ProfileScreen />
    </RequireLogin>
  );
}
