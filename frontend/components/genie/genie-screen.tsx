"use client";

import { ShoppingBag, UserRound } from "lucide-react";
import * as m from "motion/react-m";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { CartPanel } from "@/components/genie/cart-panel";
import { Composer } from "@/components/genie/composer";
import { NoticeBar } from "@/components/genie/notice-bar";
import { TurnView } from "@/components/genie/turn-view";
import { Logo } from "@/components/logo";
import { Sheet, SheetContent, SheetTrigger } from "@/components/ui/sheet";
import { useGenie } from "@/hooks/use-genie";
import { useProfile } from "@/hooks/use-profile";
import { useVoice } from "@/hooks/use-voice";
import { dietName, rupees } from "@/lib/format";
import { ideasFor } from "@/lib/ideas";

export function GenieScreen() {
  const router = useRouter();
  const genie = useGenie();
  const { chat, ready, notice, needsProfile } = genie;
  // Without a profile the chat fails in the same way, and that sends the user to /welcome.
  const [profile] = useProfile(() => {});
  const voice = useVoice(genie.setDraft);
  const bottom = useRef<HTMLDivElement>(null);

  function sendMessage(text: string) {
    const wasSpoken = voice.sending();
    void genie.sendMessage(text, wasSpoken ? voice.read : undefined);
  }

  useEffect(() => {
    if (needsProfile) router.replace("/welcome");
  }, [needsProfile, router]);

  const last = chat.turns.at(-1);
  useEffect(() => {
    // Follow the answer while it grows. The page has no other content below it.
    bottom.current?.scrollIntoView({ block: "end" });
  }, [last, chat.answering]);

  const { cart } = chat;
  const count = cart?.items.reduce((sum, item) => sum + item.quantity, 0) ?? 0;
  const panel = cart && (
    <CartPanel
      cart={cart}
      profile={profile}
      isLocked={chat.answering}
      onClearAllergen={genie.clearAllergen}
    />
  );

  return (
    <div className="grid h-dvh lg:grid-cols-[1fr_25rem]">
      <main className="flex min-h-0 min-w-0 flex-col">
        <h1 className="sr-only">Genie</h1>
        <header className="flex items-center justify-between px-4 pt-3 pb-2 sm:px-6">
          <Logo />
          <Link
            href="/profile"
            className="flex h-11 items-center gap-2 rounded-full px-3 text-muted-foreground hover:bg-secondary"
          >
            <UserRound aria-hidden className="size-5" />
            {profile ? `${dietName(profile.diet)}, ${profile.city}` : "Profile"}
          </Link>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain">
          <div className="mx-auto max-w-2xl px-4 pt-6 pb-8 sm:px-6">
            {ready && chat.turns.length === 0 && (
              <Welcome onPick={sendMessage} />
            )}
            <ol className="space-y-10">
              {chat.turns.map((turn) => (
                <TurnView
                  key={turn.id}
                  chat={chat}
                  turn={turn}
                  onConfirm={(question) => {
                    voice.stop();
                    void genie.confirm(question);
                  }}
                  onChoose={(choice, dishId) => {
                    voice.stop();
                    void genie.choose(choice, dishId);
                  }}
                  onSend={sendMessage}
                />
              ))}
            </ol>
            <div ref={bottom} />
          </div>
        </div>
        {/* A complete answer is read once. The words of the bill are part of its text. */}
        <p role="status" className="sr-only">
          {chat.answering ? "Genie is working on it." : last?.text}
        </p>

        <div className="mx-auto w-full max-w-2xl space-y-2 px-3 pt-2 pb-[max(0.75rem,env(safe-area-inset-bottom))] sm:px-6 sm:pb-6">
          {notice && <NoticeBar key={notice.text} notice={notice} onReload={genie.reload} />}
          {cart && (count > 0 || chat.turns.length > 0) && (
            <Sheet>
              <SheetTrigger className="flex h-13 w-full items-center gap-3 rounded-full bg-secondary px-5 text-left lg:hidden">
                <ShoppingBag aria-hidden className="size-5 text-primary" />
                <span className="flex-1">
                  {count === 0 ? "Cart is empty" : `${count} in your cart`}
                  {cart.extra_allergens.length > 0 && (
                    <span className="text-muted-foreground">
                      , avoiding {cart.extra_allergens.length} from chat
                    </span>
                  )}
                </span>
                {count > 0 && <span className="type-wide tabular-nums">{rupees(cart.total)}</span>}
              </SheetTrigger>
              <SheetContent title="Your cart">{panel}</SheetContent>
            </Sheet>
          )}
          {voice.problem && <NoticeBar notice={{ text: voice.problem }} onReload={genie.reload} />}
          <Composer
            draft={genie.draft}
            voice={voice}
            onSend={sendMessage}
            isLocked={!ready || chat.answering || notice?.retryAt !== undefined}
          />
        </div>
      </main>

      <aside aria-label="Your cart" className="hidden overflow-y-auto border-l bg-card/60 p-7 lg:block">
        <h2 className="type-wide mb-7 text-4xl leading-none">Your cart</h2>
        {panel}
      </aside>
    </div>
  );
}

function Welcome({ onPick }: { onPick: (idea: string) => void }) {
  // Only shown after the chat has loaded, so never in the server's HTML: no hydration mismatch.
  const [ideas] = useState(() => ideasFor(new Date()));
  return (
    <m.section initial={{ opacity: 0, y: 24 }} animate={{ opacity: 1, y: 0 }} className="pt-4 sm:pt-14">
      <h2 className="type-wide text-6xl leading-[0.9] sm:text-7xl">What do you feel like?</h2>
      <p className="mt-5 max-w-md text-lg text-muted-foreground">
        Say it in your own words. Genie finds it, fills the cart and shows you the bill first.
      </p>
      <ul className="mt-9 flex flex-col items-start gap-3">
        {ideas.map((idea) => (
          <li key={idea}>
            <button
              type="button"
              onClick={() => onPick(idea)}
              className="min-h-12 rounded-3xl rounded-br-md border border-input px-5 py-2.5 text-left text-lg transition-colors hover:border-primary hover:text-primary"
            >
              {idea}
            </button>
          </li>
        ))}
      </ul>
    </m.section>
  );
}
