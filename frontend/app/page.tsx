import Link from "next/link";
import { DemoButton } from "@/components/demo-button";
import { DishPhoto } from "@/components/dish-photo";
import { Bill } from "@/components/genie/bill";
import { Logo } from "@/components/logo";
import { buttonVariants } from "@/components/ui/button";
import type { Preview } from "@/lib/types";

/** A real dish from the menus: D0001, twice. */
const EXAMPLE: Preview = {
  confirmation_id: "",
  expires_at: "",
  restaurant: { id: "R001", name: "Chaat Hub 1" },
  items: [
    {
      dish_id: "D0001",
      name: "Mysore Masala Dosa",
      unit_price: 343,
      quantity: 2,
      line_total: 686,
      veg_type: "veg",
      spice_level: 4,
      allergens: [],
      blocked_reasons: [],
    },
  ],
  total: 686,
  max_total: 700,
  extra_allergens: [],
  eta: null,
  address: { address: null, area: "Indiranagar", city: "Bengaluru", pincode: null },
  approvals_required: [],
};

const PLATES = [
  "Hyderabadi Chicken Biryani",
  "Pani Puri",
  "Butter Chicken",
  "Idli Sambar",
  "Gulab Jamun",
  "Vada Pav",
  "Dal Makhani",
  "Chole Bhature",
];

const NEVER = ["orders without your yes.", "adds a dish that lists your allergens.", "goes over your budget without asking."];

export default function LandingPage() {
  return (
    <main className="overflow-x-clip">
      <div className="mx-auto max-w-6xl px-5 sm:px-8">
        <header className="flex items-center justify-between py-5">
          <Logo />
          <Link href="/login" className={buttonVariants({ variant: "ghost" })}>
            Log in
          </Link>
        </header>

        <section className="grid items-center gap-14 pt-12 pb-24 lg:grid-cols-[1.25fr_1fr] lg:pt-20">
          <div>
            <h1 className="type-wide text-[clamp(4rem,17vw,9.5rem)] leading-[0.82] lg:text-[clamp(6rem,10.5vw,9.5rem)]">
              Dinner, granted.
            </h1>
            <p className="mt-8 max-w-md text-xl leading-relaxed text-muted-foreground">
              Tell Genie what you want to eat. It keeps to your diet, allergies and budget, and
              shows you the bill before it orders.
            </p>
            <div className="mt-9 flex flex-wrap items-start gap-3">
              <DemoButton />
              <Link href="/signup" className={buttonVariants({ variant: "outline", size: "lg" })}>
                Sign up
              </Link>
            </div>
          </div>
          <div inert aria-hidden className="flex flex-col items-center gap-5 lg:items-stretch">
            <p className="ml-auto rounded-3xl rounded-br-md bg-secondary px-5 py-3 text-lg">
              two masala dosas under 700
            </p>
            <div className="w-full max-w-md -rotate-2">
              <Bill preview={EXAMPLE} state="open" />
            </div>
          </div>
        </section>
      </div>

      <div aria-hidden className="grid grid-cols-4 sm:grid-cols-8">
        {PLATES.map((dish) => (
          <DishPhoto key={dish} name={dish} className="aspect-square size-full rounded-none text-3xl" />
        ))}
      </div>

      <section className="mx-auto max-w-6xl px-5 py-24 sm:px-8 sm:py-32">
        <h2 className="type-wide text-4xl leading-none text-primary sm:text-6xl">Genie never</h2>
        <ul className="mt-4">
          {NEVER.map((line) => (
            <li key={line} className="type-wide border-b py-5 text-4xl leading-[1.02] sm:py-7 sm:text-6xl">
              {line}
            </li>
          ))}
        </ul>
        <p className="mt-8 max-w-xl text-lg text-muted-foreground">
          The ordering server checks this itself, on every order. Allergens come from the restaurant
          menus, so tell the restaurant too if an allergy is serious.
        </p>
      </section>

      <footer className="mx-auto flex max-w-6xl flex-wrap gap-x-6 gap-y-2 px-5 pb-10 text-muted-foreground sm:px-8">
        <span>A demo. No real food, no real payment.</span>
        <Link href="/credits" className="underline underline-offset-3">
          Photo credits
        </Link>
        <a
          href="https://github.com/divyuuu/twiggy-genie"
          target="_blank"
          rel="noreferrer"
          className="underline underline-offset-3"
        >
          Source code
        </a>
      </footer>
    </main>
  );
}
