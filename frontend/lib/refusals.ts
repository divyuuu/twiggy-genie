/** Why the server stopped something, for a person. Its own messages are written for an AI. */
import { allergenName, rupees } from "@/lib/format";

const REASONS: Record<string, string> = {
  ALLERGEN_VIOLATION: "it contains something you avoid",
  DIET_VIOLATION: "it does not fit your diet",
  RESTAURANT_CLOSED: "the restaurant is closed",
  OUT_OF_CITY: "the restaurant is in another city",
};

const STOPS: Record<string, string> = {
  APPROVAL_REQUIRED: "Paused: this order needs a second yes",
  DIFFERENT_RESTAURANT: "Your cart has dishes from another restaurant",
  UNKNOWN_ALLERGEN: "The menus do not list that allergen",
  CANNOT_CANCEL: "It is too late to cancel this order",
  EMPTY_CART: "Your cart is empty",
  NOT_FOUND: "Could not find that",
  NOTHING_FOUND: "Did not show other food instead",
  CART_CHANGED: "Your cart changed, so this needs a new preview",
  CONFIRMATION_EXPIRED: "That preview was too old, so this needs a new one",
  CONFIRMATION_INVALID: "Something changed, so this needs a new preview",
  CONFIRMATION_USED: "This was already ordered",
  NEEDS_USER_YES: "Stopped: only your yes can place an order",
  NEEDS_USER_REQUEST: "Stopped: you did not ask to cancel",
  LIMIT_NOT_STATED: "Kept the price limit you set",
};

/** Why a dish that is already in the cart cannot be ordered. */
export const blockedText = (code: string) =>
  `Blocked: ${REASONS[code] ?? "it cannot be ordered now"}`;

/** Why a tool call was refused. */
export function refusalText(code: string, details: Record<string, unknown> = {}): string {
  if (code === "ALLERGEN_VIOLATION" && Array.isArray(details.allergens)) {
    const names = new Set(details.allergens.map((cause) => allergenName(String(cause.allergen))));
    return `Blocked: it contains ${[...names].join(" and ")}`;
  }
  if (code === "OVER_MAX_TOTAL") {
    const { total, max_total } = details;
    return `Stopped: ${rupees(Number(total))} is over your limit of ${rupees(Number(max_total))}`;
  }
  if (code in REASONS) return blockedText(code);
  return STOPS[code] ?? "That did not work";
}
