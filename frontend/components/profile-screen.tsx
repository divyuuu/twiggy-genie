"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Logo } from "@/components/logo";
import { AddressFields, DietFields, LimitFields } from "@/components/profile-fields";
import { Button, buttonVariants } from "@/components/ui/button";
import { useProfile } from "@/hooks/use-profile";
import { codeOf, messageOf, send } from "@/lib/api";
import { LOCATION_NOTES, type ProfileDraft, toDraft, toRequest } from "@/lib/profile";
import { clearToken } from "@/lib/session";
import type { Profile } from "@/lib/types";

export function ProfileScreen() {
  const router = useRouter();
  const [problem, setProblem] = useState("");
  const [profile] = useProfile((error) => {
    if (codeOf(error) === "PROFILE_INCOMPLETE") router.replace("/welcome");
    else setProblem(messageOf(error));
  });

  return (
    <main className="mx-auto max-w-2xl px-5 py-6">
      <header className="flex items-center justify-between">
        <Logo />
        <Link href="/genie" className={buttonVariants({ variant: "outline" })}>
          Back to Genie
        </Link>
      </header>
      <h1 className="type-wide mt-14 mb-10 text-5xl leading-[0.95] sm:text-6xl">Your profile</h1>
      {profile ? <ProfileForm profile={profile} /> : <p role="status">{problem || "Loading"}</p>}
      <div className="mt-14 border-t pt-6">
        <Button variant="outline" onClick={clearToken}>
          Log out
        </Button>
        <p className="mt-3 text-muted-foreground">
          This removes your login from this browser. A demo user cannot log in again.
        </p>
      </div>
    </main>
  );
}

function ProfileForm({ profile }: { profile: Profile }) {
  const [draft, setDraft] = useState(() => toDraft(profile));
  const [status, setStatus] = useState<{ text: string; isError: boolean } | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const change = (values: Partial<ProfileDraft>) => {
    setDraft((old) => ({ ...old, ...values }));
    setStatus(null);
  };

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (isSaving) return;
    setIsSaving(true);
    setStatus(null);
    try {
      const saved = await send<Profile>("PUT", "/api/profile", toRequest(draft));
      setDraft(toDraft(saved));
      setStatus({ text: `Saved. ${LOCATION_NOTES[saved.location_source]}`, isError: false });
    } catch (error) {
      setStatus({ text: messageOf(error), isError: true });
    }
    setIsSaving(false);
  }

  return (
    <form onSubmit={save} className="space-y-12">
      <section>
        <h2 className="type-wide mb-5 text-2xl">What you eat</h2>
        <DietFields draft={draft} onChange={change} />
      </section>
      <section>
        <h2 className="type-wide mb-5 text-2xl">What to avoid</h2>
        <LimitFields draft={draft} onChange={change} />
      </section>
      <section>
        <h2 className="type-wide mb-5 text-2xl">Where it goes</h2>
        <AddressFields draft={draft} onChange={change} />
      </section>
      <div>
        <Button type="submit" size="lg" disabled={isSaving}>
          {isSaving ? "Saving" : "Save"}
        </Button>
        <p role="status" className={status?.isError ? "mt-4 text-destructive" : "mt-4"}>
          {status?.text}
        </p>
      </div>
    </form>
  );
}
