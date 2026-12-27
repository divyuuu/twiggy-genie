import type { Diet, Profile } from "@/lib/types";

/** What the form holds. Everything the user types is text until it is saved. */
export type ProfileDraft = {
  diet: Diet | "";
  allergens: string[];
  budget: string;
  city: string;
  area: string;
  pincode: string;
  address: string;
  /** Only after the user pressed "Use my location". */
  point: { lat: number; lng: number } | null;
};

export const NEW_PROFILE: ProfileDraft = {
  diet: "",
  allergens: [],
  budget: "",
  city: "",
  area: "",
  pincode: "",
  address: "",
  point: null,
};

export const toDraft = (profile: Profile): ProfileDraft => ({
  diet: profile.diet,
  allergens: profile.allergens,
  budget: profile.budget === null ? "" : String(profile.budget),
  city: profile.city,
  area: profile.area ?? "",
  pincode: profile.pincode ?? "",
  address: profile.address ?? "",
  point: null,
});

/** The body of PUT /api/profile. The server checks every value. */
export const toRequest = (draft: ProfileDraft) => ({
  diet: draft.diet,
  allergens: draft.allergens,
  budget: draft.budget === "" ? null : Number(draft.budget),
  city: draft.city,
  area: draft.area,
  pincode: draft.pincode,
  address: draft.address.trim() || null,
  ...(draft.point ?? {}),
});

export const LOCATION_NOTES: Record<Profile["location_source"], string> = {
  browser: "Delivery times are measured from your location.",
  geocoded: "We found your area, so delivery times are measured from there.",
  city_centre:
    "We could not place your address, so delivery times are measured from the city centre.",
};
