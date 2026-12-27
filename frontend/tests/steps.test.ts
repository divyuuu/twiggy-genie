import { describe, expect, it } from "vitest";
import { parts, type Turn } from "@/lib/chat";
import { photoOf } from "@/lib/dishes";
import { rupees } from "@/lib/format";
import { describeStep } from "@/lib/steps";
import { cart, preview, SUMMARY } from "./samples";

const step = (tool: string, input = {}, ok?: boolean, output?: object) =>
  describeStep({ id: 1, at: 0, tool, input, ok, output: output as Record<string, unknown> });
const failed = (code: string, details = {}, message = "Something the user's AI should know.") =>
  step("add_to_cart", {}, false, { error: { code, message, hint: "", details } });

describe("a tool step", () => {
  it("says what it searches for, and what it found", () => {
    const input = { query: "dosa", max_price: 300, exclude_allergens: ["tree_nut"] };
    const words = `dosa under ${rupees(300)} without tree nuts`;
    expect(step("search_restaurants", input)).toBe(`Searching for ${words}`);
    expect(step("search_restaurants", input, true, { total_restaurants: 1 })).toBe(
      `Found ${words} at 1 place`,
    );
    expect(step("search_restaurants", input, true, { total_restaurants: 0 })).toBe(
      `No match for ${words}`,
    );
  });

  it('never hides a filter, so that "No match" is true', () => {
    const search = (input: object) =>
      step("search_restaurants", { query: "grilled chicken", ...input }, true, {
        total_restaurants: 0,
      });
    expect(search({ min_spice: 3 })).toBe("No match for grilled chicken that is spicy");
    expect(search({ max_spice: 2 })).toBe("No match for grilled chicken that is not too spicy");
    expect(search({ min_spice: 2, max_spice: 3 })).toBe(
      "No match for grilled chicken that is spicy, but not too spicy",
    );
    expect(search({ min_rating: 4.5 })).toBe("No match for grilled chicken rated 4.5 or more");
    expect(search({ max_eta_minutes: 30 })).toBe("No match for grilled chicken within 30 minutes");
    // These are how a search says that it has no filter.
    expect(search({ min_spice: 0, min_rating: 0, max_spice: null })).toBe(
      "No match for grilled chicken",
    );
  });

  it("names the dish it added", () => {
    const input = { dish_id: "D0001", quantity: 2 };
    expect(step("add_to_cart", input, true, cart())).toBe("Added 2 × Mysore Masala Dosa");
  });

  it("explains a refusal to a person, not to an AI", () => {
    const allergens = [
      { dish_id: "D0010", allergen: "peanut", source: "profile" },
      { dish_id: "D0010", allergen: "peanut", source: "chat" },
    ];
    expect(failed("ALLERGEN_VIOLATION", { allergens })).toBe("Blocked: it contains peanuts");
    expect(failed("OVER_MAX_TOTAL", { total: 686, max_total: 300 })).toBe(
      `Stopped: ${rupees(686)} is over your limit of ${rupees(300)}`,
    );
    for (const code of ["APPROVAL_REQUIRED", "DIET_VIOLATION", "NEEDS_USER_YES", "SOMETHING_NEW"]) {
      expect(failed(code)).not.toMatch(/user/i);
      expect(failed(code)).not.toBe("");
    }
  });

  it("has words for a tool it does not know", () => {
    expect(step("a_new_tool")).toBe("Working");
    expect(step("a_new_tool", {}, true, {})).toBe("Done");
  });
});

describe("text and steps", () => {
  const run = (id: number, at: number) => ({ id, at, tool: "view_cart", input: {} });

  it("stay in the order in which they arrived", () => {
    const turn: Turn = {
      id: 0,
      user: "hi",
      text: "Let me look.\n\nHere is one.",
      steps: [run(1, 12), run(2, 12)],
      card: null,
    };
    expect(parts(turn)).toEqual([
      { text: "Let me look." },
      { steps: [run(1, 12), run(2, 12)] },
      { text: "Here is one." },
    ]);
  });

  it("leave out the summary that the bill already shows", () => {
    const turn: Turn = {
      id: 0,
      user: "hi",
      text: `Found it.\n\n${SUMMARY}`,
      steps: [run(1, 9)],
      card: { type: "preview", data: preview() },
    };
    expect(parts(turn)).toEqual([{ text: "Found it." }, { steps: [run(1, 9)] }]);
  });
});

it("never breaks a price over two lines", () => {
  expect(rupees(1234)).toBe("Rs\u00a01,234");
});

it("looks a photo up only by the exact name of a dish we know", () => {
  for (const name of ["constructor", "__proto__", "../../etc", "https://evil.example/a.png"]) {
    expect(photoOf(name)).toBeNull();
  }
});
