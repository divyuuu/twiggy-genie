import type { Metadata } from "next";
import { Logo } from "@/components/logo";
import { PHOTOS } from "@/lib/dishes";

export const metadata: Metadata = { title: "Photo credits" };

/** The licences of the photos ask for the author, the licence, the source and any changes. */
export default function CreditsPage() {
  return (
    <main className="mx-auto max-w-2xl px-5 py-6">
      <Logo />
      <h1 className="type-wide mt-14 text-5xl leading-[0.95] sm:text-6xl">Photo credits</h1>
      <p className="mt-6 max-w-lg text-lg text-muted-foreground">
        The photos show what a dish usually looks like, not what a restaurant sends. They come from
        Wikimedia Commons. We cropped them to a square and made them smaller. Each changed photo
        keeps the licence of the original.
      </p>
      <ul className="mt-10 divide-y">
        {Object.entries(PHOTOS).map(([dish, photo]) => (
          <li key={dish} className="py-4 leading-snug wrap-anywhere">
            <span className="block font-semibold">{dish}</span>
            <a className="underline underline-offset-3" href={photo.source} target="_blank" rel="noreferrer">
              {photo.title}
            </a>{" "}
            by {photo.author},{" "}
            {photo.licence_url ? (
              <a
                className="underline underline-offset-3"
                href={photo.licence_url}
                target="_blank"
                rel="noreferrer"
              >
                {photo.licence}
              </a>
            ) : (
              photo.licence
            )}
          </li>
        ))}
      </ul>
    </main>
  );
}
