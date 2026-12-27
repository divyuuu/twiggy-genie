"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Logo } from "@/components/logo";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { messageOf, send, wakeUp } from "@/lib/api";
import { saveToken } from "@/lib/session";

const TEXTS = {
  signup: {
    title: "Make an account",
    button: "Sign up",
    other: "I already have an account",
    otherHref: "/login",
    next: "/welcome",
  },
  login: {
    title: "Welcome back",
    button: "Log in",
    other: "I need an account",
    otherHref: "/signup",
    next: "/genie",
  },
};

export function AuthForm({ kind }: { kind: "signup" | "login" }) {
  const texts = TEXTS[kind];
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [problem, setProblem] = useState("");
  const [isWorking, setIsWorking] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (isWorking) return;
    setIsWorking(true);
    setProblem("");
    try {
      await wakeUp();
      const { token } = await send<{ token: string }>("POST", `/api/auth/${kind}`, {
        email,
        password,
      });
      saveToken(token);
      router.replace(texts.next);
    } catch (error) {
      setProblem(messageOf(error));
      setIsWorking(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col px-5 py-6">
      <Logo />
      <form onSubmit={submit} className="my-auto space-y-5 py-12">
        <h1 className="type-wide mb-9 text-5xl leading-[0.95]">{texts.title}</h1>
        <Field label="Email">
          {(field) => (
            <Input
              {...field}
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          )}
        </Field>
        <Field label="Password" hint={kind === "signup" ? "At least 8 characters." : undefined}>
          {(field) => (
            <Input
              {...field}
              type="password"
              required
              minLength={kind === "signup" ? 8 : undefined}
              maxLength={128}
              autoComplete={kind === "signup" ? "new-password" : "current-password"}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          )}
        </Field>
        <p role="alert" className="min-h-6 text-destructive">
          {problem}
        </p>
        <Button type="submit" size="lg" className="w-full" disabled={isWorking}>
          {isWorking ? "One moment" : texts.button}
        </Button>
        <p className="text-center">
          <Link href={texts.otherHref} className="underline underline-offset-4">
            {texts.other}
          </Link>
        </p>
      </form>
    </main>
  );
}
