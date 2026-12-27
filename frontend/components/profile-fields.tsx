"use client";

import { LocateFixed } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { fieldStyle, Input } from "@/components/ui/input";
import { allergenName, CITIES, DIETS, TRACKED_ALLERGENS } from "@/lib/format";
import type { ProfileDraft } from "@/lib/profile";

/** The three parts of the profile. Onboarding shows them one by one, the profile page together. */
type Props = { draft: ProfileDraft; onChange: (change: Partial<ProfileDraft>) => void };

const choice =
  "cursor-pointer border border-input transition-colors hover:bg-secondary has-checked:border-primary has-checked:bg-primary has-checked:text-primary-foreground has-focus-visible:outline-2 has-focus-visible:outline-offset-3 has-focus-visible:outline-ring";

export function DietFields({ draft, onChange }: Props) {
  return (
    <fieldset>
      <legend className="sr-only">Diet</legend>
      <div className="grid gap-3 sm:grid-cols-2">
        {DIETS.map((diet) => (
          <label key={diet.id} className={`${choice} group block rounded-xl p-4 sm:p-5`}>
            <input
              type="radio"
              name="diet"
              required
              className="sr-only"
              checked={draft.diet === diet.id}
              onChange={() => onChange({ diet: diet.id })}
            />
            <span className="type-wide block text-2xl leading-tight">{diet.name}</span>
            <span className="text-muted-foreground group-has-checked:text-primary-foreground">
              {diet.about}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function LimitFields({ draft, onChange }: Props) {
  function toggle(allergen: string) {
    const has = draft.allergens.includes(allergen);
    const allergens = has
      ? draft.allergens.filter((other) => other !== allergen)
      : [...draft.allergens, allergen];
    onChange({ allergens });
  }
  return (
    <div className="space-y-8">
      <fieldset>
        <legend className="mb-3 font-medium">Allergens to avoid</legend>
        <div className="flex flex-wrap gap-2.5">
          {TRACKED_ALLERGENS.map((allergen) => (
            <label
              key={allergen}
              className={`${choice} flex h-12 items-center rounded-full px-5 text-lg first-letter:uppercase`}
            >
              <input
                type="checkbox"
                className="sr-only"
                checked={draft.allergens.includes(allergen)}
                onChange={() => toggle(allergen)}
              />
              <span className="first-letter:uppercase">{allergenName(allergen)}</span>
            </label>
          ))}
        </div>
        <p className="mt-3 text-muted-foreground">
          The menus list only these seven. We cannot check for anything else, such as fish or sesame.
        </p>
      </fieldset>
      <Field
        label="Budget for one order, in rupees"
        hint="Genie asks you again before it orders for more. Leave it empty if you have no budget."
      >
        {(field) => (
          <Input
            {...field}
            type="number"
            inputMode="numeric"
            min={0}
            max={1000000}
            step={1}
            placeholder="500"
            className="max-w-48"
            value={draft.budget}
            onChange={(event) => onChange({ budget: event.target.value })}
          />
        )}
      </Field>
    </div>
  );
}

export function AddressFields({ draft, onChange }: Props) {
  const [locating, setLocating] = useState(false);
  const [problem, setProblem] = useState("");

  /** The browser asks for permission only now, after the user pressed the button. */
  function locate() {
    if (!("geolocation" in navigator)) {
      setProblem("This browser cannot share a location. Your area and PIN code work too.");
      return;
    }
    setLocating(true);
    setProblem("");
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        setLocating(false);
        onChange({ point: { lat: coords.latitude, lng: coords.longitude } });
      },
      () => {
        setLocating(false);
        setProblem("We could not get your location. Your area and PIN code work too.");
      },
      { timeout: 15_000, maximumAge: 60_000 },
    );
  }

  return (
    <div className="space-y-5">
      <Field label="City">
        {(field) => (
          <select
            {...field}
            required
            className={fieldStyle}
            value={draft.city}
            onChange={(event) => onChange({ city: event.target.value })}
          >
            <option value="" disabled>
              Choose a city
            </option>
            {CITIES.map((city) => (
              <option key={city}>{city}</option>
            ))}
          </select>
        )}
      </Field>
      <div className="grid gap-5 sm:grid-cols-[2fr_1fr]">
        <Field label="Area">
          {(field) => (
            <Input
              {...field}
              required
              maxLength={200}
              autoComplete="address-level3"
              placeholder="Indiranagar"
              value={draft.area}
              onChange={(event) => onChange({ area: event.target.value })}
            />
          )}
        </Field>
        <Field label="PIN code">
          {(field) => (
            <Input
              {...field}
              required
              inputMode="numeric"
              autoComplete="postal-code"
              pattern="[1-9][0-9]{5}"
              maxLength={6}
              title="Six digits"
              placeholder="560038"
              value={draft.pincode}
              onChange={(event) => onChange({ pincode: event.target.value })}
            />
          )}
        </Field>
      </div>
      <Field label="House and street">
        {(field) => (
          <Input
            {...field}
            maxLength={200}
            autoComplete="street-address"
            placeholder="12, 100 Feet Road"
            value={draft.address}
            onChange={(event) => onChange({ address: event.target.value })}
          />
        )}
      </Field>
      <div>
        <Button variant="outline" disabled={locating} onClick={locate}>
          <LocateFixed aria-hidden />
          {locating ? "Finding you" : draft.point ? "Update my location" : "Use my location"}
        </Button>
        <p role="status" className="mt-3 text-muted-foreground">
          {problem ||
            (draft.point
              ? "Got it. We use it for delivery times once you save."
              : "Optional. It makes delivery times more exact.")}
        </p>
      </div>
      <p className="text-sm text-muted-foreground">
        We look up your area and PIN code with OpenStreetMap, never your street. Data ©{" "}
        <a
          className="underline underline-offset-3"
          href="https://www.openstreetmap.org/copyright"
          target="_blank"
          rel="noreferrer"
        >
          OpenStreetMap contributors
        </a>
      </p>
    </div>
  );
}
