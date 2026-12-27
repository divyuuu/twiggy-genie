/**
 * Photos of dishes. The dataset has 46 dishes in different sizes, and photos.json lists the file
 * for each one. A name from the server is only looked up here. It never becomes part of a link.
 */
import list from "@/lib/photos.json";

export type Photo = {
  file: string;
  title: string;
  author: string;
  licence: string;
  licence_url: string | null;
  source: string;
};

export const PHOTOS = list as Record<string, Photo>;

export const baseName = (name: string) => name.replace(/ \((Regular|Large|Combo|Special)\)$/, "");

export function photoOf(name: string): Photo | null {
  const base = baseName(name);
  return Object.hasOwn(PHOTOS, base) ? PHOTOS[base] : null;
}
