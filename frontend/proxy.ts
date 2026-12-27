/**
 * Security headers for every page. The user's token is in localStorage, so the most important
 * rule is that no foreign script can run here, and that data can go only to our own API.
 */
import { type NextRequest, NextResponse } from "next/server";

const API = new URL(process.env.NEXT_PUBLIC_API_URL!).origin;
const isDev = process.env.NODE_ENV === "development";

function policy(nonce: string): string {
  const rules = [
    "default-src 'self'",
    // Only scripts that carry this page's random nonce run. React needs eval in development.
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${isDev ? " 'unsafe-eval'" : ""}`,
    `style-src 'self' ${isDev ? "'unsafe-inline'" : `'nonce-${nonce}'`}`,
    // Animations set style attributes. They cannot load or run anything.
    "style-src-attr 'unsafe-inline'",
    `connect-src 'self' ${API}`,
    "img-src 'self' data:",
    "font-src 'self'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ];
  if (API.startsWith("https:")) rules.push("upgrade-insecure-requests");
  return rules.join("; ");
}

export function proxy(request: NextRequest) {
  const nonce = Buffer.from(crypto.randomUUID()).toString("base64");
  // Next.js reads the nonce from the request and puts it on its own scripts.
  const headers = new Headers(request.headers);
  headers.set("Content-Security-Policy", policy(nonce));
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", policy(nonce));
  response.headers.set("Referrer-Policy", "no-referrer");
  response.headers.set("X-Content-Type-Options", "nosniff");
  response.headers.set("X-Frame-Options", "DENY");
  response.headers.set("Permissions-Policy", "geolocation=(self), microphone=(self), camera=()");
  return response;
}

// Not for files that never change, such as scripts and photos.
export const config = { matcher: "/((?!_next/static|dishes/|icon.svg).*)" };
