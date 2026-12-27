import { describe, expect, it } from "vitest";
import { ideasFor } from "@/lib/ideas";

/** That time in India. */
const at = (time: string, day = "2026-12-27") => new Date(`${day}T${time}:00+05:30`);

const BREAKFAST = ideasFor(at("08:00"));
const LUNCH = ideasFor(at("13:00"));
const SNACK = ideasFor(at("17:00"));
const DINNER = ideasFor(at("20:00"));
const LATE = ideasFor(at("02:00"));
const ALL = [BREAKFAST, LUNCH, SNACK, DINNER, LATE];

describe("the ideas on the welcome screen", () => {
  it.each([
    ["04:59", LATE],
    ["05:00", BREAKFAST],
    ["10:59", BREAKFAST],
    ["11:00", LUNCH],
    ["15:59", LUNCH],
    ["16:00", SNACK],
    ["18:59", SNACK],
    ["19:00", DINNER],
    ["22:59", DINNER],
    ["23:00", LATE],
    ["23:59", LATE],
    ["00:00", LATE],
  ])("fit the time at %s", (time, ideas) => {
    expect(ideasFor(at(time))).toEqual(ideas);
    // India has no daylight saving.
    expect(ideasFor(at(time, "2026-07-01"))).toEqual(ideas);
  });

  it("use the time in India, wherever the browser is", () => {
    expect(ideasFor(new Date("2026-12-26T23:29:00Z"))).toEqual(LATE);
    expect(ideasFor(new Date("2026-12-26T23:30:00Z"))).toEqual(BREAKFAST);
  });

  it("are four different ones, and differ between the parts of the day", () => {
    for (const ideas of ALL) expect(new Set(ideas).size).toBe(4);
    expect(new Set(ALL.map((ideas) => ideas.join())).size).toBe(5);
  });

  it("never look like another button of the page", () => {
    // The browser tests find buttons by a part of their name, at any hour.
    const others = /send|next|speak|stop|sign up|log out|confirm|cancel|cart|yes|show me|keep|demo/i;
    for (const idea of ALL.flat()) expect(idea).not.toMatch(others);
  });
});
