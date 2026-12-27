/** What the buttons on the welcome screen say. The hours are the same as in the backend. */
const PARTS_OF_THE_DAY = [
  {
    firstHour: 5, // Breakfast
    ideas: [
      "One masala dosa, please",
      "What should I eat now?",
      "Breakfast for two under 600",
      "Kuch halka nashta mangwa do",
    ],
  },
  {
    firstHour: 11, // Lunch
    ideas: [
      "Lunch for two under 600",
      "What should I eat now?",
      "Something with paneer, not too spicy",
      "Kuch teekha mangwa do",
    ],
  },
  {
    firstHour: 16, // Snack
    ideas: [
      "A snack under 150",
      "What should I eat now?",
      "One masala dosa, please",
      "Kuch meetha mangwa do",
    ],
  },
  {
    firstHour: 19, // Dinner
    ideas: [
      "Dinner for two under 600",
      "What should I eat now?",
      "Something with paneer, not too spicy",
      "Kuch meetha mangwa do",
    ],
  },
  {
    firstHour: 23, // Late night
    ideas: [
      "I want noodles",
      "What should I eat now?",
      "A dessert under 200",
      "Kuch halka mangwa do",
    ],
  },
];

const INDIA_IS_AHEAD_MS = 5.5 * 60 * 60 * 1000; // Of UTC, all year.

export function ideasFor(now: Date): string[] {
  const hour = new Date(now.getTime() + INDIA_IS_AHEAD_MS).getUTCHours();
  // Before 5 it is still late night.
  const part = PARTS_OF_THE_DAY.findLast((p) => p.firstHour <= hour) ?? PARTS_OF_THE_DAY.at(-1)!;
  return part.ideas;
}
