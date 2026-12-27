import { Lock, X } from "lucide-react";
import { AnimatePresence } from "motion/react";
import * as m from "motion/react-m";
import Link from "next/link";
import { AskTwice } from "@/components/ask-twice";
import { DishPhoto } from "@/components/dish-photo";
import { VegMark } from "@/components/veg-mark";
import { allergenName, minutes, rupees } from "@/lib/format";
import { blockedText } from "@/lib/refusals";
import type { Cart, CartItem, Profile } from "@/lib/types";

type Props = {
  cart: Cart;
  profile: Profile | null;
  /** While Genie answers, the cart can change at any moment. */
  isLocked: boolean;
  onClearAllergen: (allergen: string) => Promise<void>;
};

/** The cart as the server has it. Dishes are changed by asking Genie. */
export function CartPanel({ cart, profile, isLocked, onClearAllergen }: Props) {
  return (
    <div className="flex flex-col gap-7">
      {cart.items.length > 0 ? (
        <Contents cart={cart} />
      ) : (
        <p className="text-lg text-muted-foreground">Nothing here yet. Tell Genie what you feel like.</p>
      )}

      {(cart.extra_allergens.length > 0 || !!profile?.allergens.length) && (
        <section aria-label="Allergens Genie avoids">
          <h3 className="mb-3 text-muted-foreground">Genie avoids</h3>
          <ul className="flex flex-col items-start gap-2">
            <AnimatePresence initial={false}>
              {cart.extra_allergens.map((allergen) => (
                <m.li
                  key={allergen}
                  initial={{ opacity: 0, scale: 0.85 }}
                  animate={{ opacity: 1, scale: 1 }}
                  exit={{ opacity: 0, scale: 0.85 }}
                >
                  <ChatAllergen
                    allergen={allergen}
                    isInProfile={profile?.allergens.includes(allergen) ?? false}
                    isLocked={isLocked}
                    onClear={onClearAllergen}
                  />
                </m.li>
              ))}
            </AnimatePresence>
            {profile?.allergens.map((allergen) => (
              <li key={allergen}>
                <Link
                  href="/profile"
                  className="flex h-11 items-center gap-2 rounded-full border px-4 text-muted-foreground hover:bg-secondary"
                >
                  <Lock aria-hidden className="size-4" />
                  No {allergenName(allergen)}, from your profile
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function Contents({ cart }: { cart: Cart }) {
  return (
    <section aria-label="Dishes">
      <h3 className="type-wide text-xl leading-tight">{cart.restaurant?.name}</h3>
      <ul className="mt-4 space-y-4">
        {cart.items.map((item) => (
          <Dish key={item.dish_id} item={item} />
        ))}
      </ul>
      <div className="mt-5 flex items-baseline justify-between border-t pt-4">
        <span>Total</span>
        <span className="type-wide text-2xl tabular-nums">{rupees(cart.total)}</span>
      </div>
      {cart.max_total !== null && (
        <p className="text-right text-muted-foreground">Your limit is {rupees(cart.max_total)}</p>
      )}
      {cart.eta && (
        <p className="mt-2 text-muted-foreground">
          About {minutes(cart.eta.eta_minutes)}: {cart.eta.prep_minutes} to cook and{" "}
          {Math.round(cart.eta.travel_minutes)} to travel{" "}
          <span className="whitespace-nowrap">{cart.eta.distance_km.toFixed(1)} km</span>
          {cart.eta.is_approximate && ", measured from the city centre"}.
        </p>
      )}
    </section>
  );
}

function Dish({ item }: { item: CartItem }) {
  return (
    <li className="flex items-center gap-3">
      <DishPhoto name={item.name} className="size-14" />
      <div className="min-w-0 flex-1 leading-snug">
        <p>
          <VegMark type={item.veg_type} className="mr-1.5 -translate-y-px" />
          {item.name}
        </p>
        <p className="text-muted-foreground tabular-nums">
          {item.quantity} × {rupees(item.unit_price)}
        </p>
        {item.blocked_reasons.map((reason) => (
          <p key={reason} className="text-destructive">
            {blockedText(reason)}
          </p>
        ))}
      </div>
      <span className="tabular-nums">{rupees(item.line_total)}</span>
    </li>
  );
}

function ChatAllergen({
  allergen,
  isInProfile,
  isLocked,
  onClear,
}: {
  allergen: string;
  isInProfile: boolean;
  isLocked: boolean;
  onClear: (allergen: string) => Promise<void>;
}) {
  const name = allergenName(allergen);
  return (
    <AskTwice
      question={
        isInProfile
          ? `Clear this from the chat? Your profile still avoids ${name}.`
          : `Allow ${name} again? Genie will stop avoiding it.`
      }
      yes={isInProfile ? "Yes, clear it" : `Yes, allow ${name}`}
      no="Keep avoiding"
      onYes={() => onClear(allergen)}
    >
      {(ask) => (
        <span className="flex h-11 items-center rounded-full bg-primary pl-4 font-medium text-primary-foreground">
          No {name}, from chat
          <button
            type="button"
            disabled={isLocked}
            onClick={ask}
            aria-label={`Stop avoiding ${name}`}
            className="ml-1 grid size-11 place-items-center rounded-full outline-offset-[-4px] hover:bg-black/10 focus-visible:outline-primary-foreground disabled:opacity-40"
          >
            <X aria-hidden className="size-5" />
          </button>
        </span>
      )}
    </AskTwice>
  );
}
