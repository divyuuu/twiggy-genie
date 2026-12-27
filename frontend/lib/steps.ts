/** Turns a tool call into a line that a person can read. All values are shown as plain text. */
import type { Step } from "@/lib/chat";
import { allergenName, minutes, rupees } from "@/lib/format";
import { refusalText } from "@/lib/refusals";
import type { Cart, ErrorBody } from "@/lib/types";

export type FoundDish = { id: string; name: string; price: number; restaurant: string };
type Search = {
  total_restaurants: number;
  restaurants: { name: string; dishes: { id: string; name: string; price: number }[] }[];
};

const RUNNING: Record<string, string> = {
  get_menu: "Reading the menu",
  add_to_cart: "Adding it to your cart",
  update_cart_item: "Changing your cart",
  view_cart: "Looking at your cart",
  preview_order: "Checking price, allergens and address",
  place_order: "Placing your order",
  track_order: "Looking up your order",
  cancel_order: "Cancelling your order",
  past_orders: "Looking at your past orders",
};

const DONE: Record<string, string> = {
  update_cart_item: "Changed your cart",
  view_cart: "Looked at your cart",
  preview_order: "Checked price, allergens and address",
  place_order: "Order placed",
  track_order: "Found your order",
  cancel_order: "Order cancelled",
  past_orders: "Looked at your past orders",
};

export function describeStep(step: Step): string {
  const { tool, input, ok, output } = step;
  if (ok === false) {
    const error = (output as { error?: ErrorBody } | undefined)?.error;
    return refusalText(error?.code ?? "", error?.details);
  }
  if (tool === "search_restaurants") {
    const what = searchWords(input);
    if (!output) return `Searching for ${what}`;
    const count = (output as Search).total_restaurants;
    if (!count) return `No match for ${what}`;
    return `Found ${what} at ${count} ${count === 1 ? "place" : "places"}`;
  }
  if (tool === "get_menu" && output) {
    return `Read the menu of ${(output as { restaurant: { name: string } }).restaurant.name}`;
  }
  if (tool === "add_to_cart" && output) {
    const added = (output as Cart).items.find((item) => item.dish_id === input.dish_id);
    return added ? `Added ${input.quantity ?? 1} × ${added.name}` : "Added it to your cart";
  }
  return output ? (DONE[tool] ?? "Done") : (RUNNING[tool] ?? "Working");
}

/** Names every filter. Without one of them, "No match for dosa" could be untrue. */
function searchWords(input: Step["input"]): string {
  const { query, cuisine, veg_only, max_price, min_rating, max_eta_minutes } = input;
  const { min_spice, max_spice, exclude_allergens } = input;
  const words = [String(query || cuisine || "food")];
  if (query && cuisine) words.push(`(${cuisine})`);
  if (veg_only) words.unshift("veg");
  if (typeof max_price === "number") words.push(`under ${rupees(max_price)}`);
  if (min_rating) words.push(`rated ${min_rating} or more`);
  if (max_eta_minutes) words.push(`within ${minutes(Number(max_eta_minutes))}`);
  const spice = [min_spice ? "spicy" : "", typeof max_spice === "number" ? "not too spicy" : ""];
  if (spice.some(Boolean)) words.push(`that is ${spice.filter(Boolean).join(", but ")}`);
  if (Array.isArray(exclude_allergens) && exclude_allergens.length) {
    words.push(`without ${exclude_allergens.map((a) => allergenName(String(a))).join(" or ")}`);
  }
  return words.join(" ");
}

/** A few of the dishes that a search found, to show as photos. */
export function dishesFound(step: Step): FoundDish[] {
  if (step.tool !== "search_restaurants" || !step.ok || !step.output) return [];
  return (step.output as Search).restaurants
    .flatMap((place) => place.dishes.map((dish) => ({ ...dish, restaurant: place.name })))
    .slice(0, 8);
}
