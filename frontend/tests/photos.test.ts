import { existsSync, readdirSync, readFileSync } from "node:fs";
import { expect, test } from "vitest";
import { baseName, PHOTOS, photoOf } from "@/lib/dishes";

const dishes: { name: string }[] = JSON.parse(readFileSync("../data/dishes.json", "utf8"));
const names = new Set(dishes.map((dish) => baseName(dish.name)));

test("every photo belongs to a dish, exists, and names its author and a licence we may use", () => {
  for (const [dish, photo] of Object.entries(PHOTOS)) {
    expect(names, dish).toContain(dish);
    expect(existsSync(`public${photo.file}`), dish).toBe(true);
    expect(photo.author, dish).not.toBe("");
    expect(photo.author, dish).not.toMatch(/[<>]/);
    expect(photo.licence, dish).toMatch(/^(Public domain|CC0|CC BY(-SA)? \d\.\d)$/);
    expect(photo.source, dish).toMatch(/^https:\/\/commons\.wikimedia\.org\/wiki\/File:/);
  }
});

test("no photo in the folder is without credit", () => {
  const credited = Object.values(PHOTOS).map((photo) => photo.file);
  expect(readdirSync("public/dishes").map((file) => `/dishes/${file}`).sort()).toEqual(credited.sort());
});

test("every size of a dish has the same photo, and an unknown dish has none", () => {
  expect(photoOf("Masala Dosa (Combo)")).toEqual(photoOf("Masala Dosa"));
  expect(photoOf("Masala Dosa")).not.toBeNull();
  for (const name of ["constructor", "../secret", "Pizza"]) expect(photoOf(name)).toBeNull();
});
