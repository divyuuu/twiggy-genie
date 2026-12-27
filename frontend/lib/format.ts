/** With a space that never breaks, so a price stays on one line. */
export const rupees = (amount: number) => `Rs\u00a0${amount.toLocaleString("en-IN")}`;

export const minutes = (count: number) => (count === 1 ? "1 minute" : `${count} minutes`);

const ALLERGENS: Record<string, string> = {
  dairy: "dairy",
  gluten: "gluten",
  soy: "soy",
  peanut: "peanuts",
  tree_nut: "tree nuts",
  egg: "egg",
  shellfish: "shellfish",
};
/** The allergens that the menu data tracks, in the order we show them. */
export const TRACKED_ALLERGENS = Object.keys(ALLERGENS);
export const allergenName = (id: string) => ALLERGENS[id] ?? id;

export const DIETS = [
  { id: "veg", name: "Veg", about: "No meat, fish or egg" },
  { id: "jain", name: "Jain", about: "Only dishes marked Jain-friendly" },
  { id: "eggetarian", name: "Eggetarian", about: "Veg, and dishes with egg" },
  { id: "nonveg", name: "Non-veg", about: "Everything on the menu" },
] as const;
export const dietName = (id: string) => DIETS.find((diet) => diet.id === id)?.name ?? id;

export const CITIES = ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"];
