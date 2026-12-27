import { type APIRequestContext, expect, type Page, test as base } from "@playwright/test";

export const API = "http://localhost:8000";

/** Every test also fails if the page breaks, breaks its security policy or scrolls sideways. */
export const test = base.extend<{ watch: void }>({
  watch: [
    async ({ page }, use) => {
      const problems: string[] = [];
      page.on("pageerror", (error) => problems.push(error.message));
      page.on("dialog", (dialog) => {
        problems.push(`dialog: ${dialog.message()}`);
        void dialog.dismiss();
      });
      page.on("console", (message) => {
        // A refused request (4xx) also appears here. The tests check those themselves.
        const isRefusal = message.text().startsWith("Failed to load resource");
        if (message.type() === "error" && !isRefusal) problems.push(message.text());
      });
      await use();
      expect(problems).toEqual([]);
      const sideways = await page.evaluate(
        () => document.documentElement.scrollWidth - window.innerWidth,
      );
      expect(sideways, "sideways scroll").toBeLessThanOrEqual(0);
    },
    { auto: true },
  ],
});
export { expect };

export const USER = { diet: "veg", allergens: ["peanut"], city: "Bengaluru" };

/** Open Genie as a fresh user, without the sign up form. Returns the user's token. */
export async function openGenie(page: Page, request: APIRequestContext, profile = {}) {
  const answer = await request.post(`${API}/api/eval/token`, { data: { ...USER, ...profile } });
  const { token } = await answer.json();
  await page.goto("/");
  await page.evaluate((value) => localStorage.setItem("genie-token", value), token);
  await page.goto("/genie");
  await expect(page.getByRole("heading", { name: "What do you feel like?" })).toBeVisible();
  return token as string;
}

export async function say(page: Page, text: string) {
  await page.getByLabel("Message to Genie").fill(text);
  await page.getByRole("button", { name: "Send" }).click();
}

/** Every request that could place an order. */
export function watchConfirms(page: Page) {
  const bodies: { confirmation_id: string; approve: string[] }[] = [];
  page.on("request", (request) => {
    if (request.method() !== "POST") return;
    if (request.url().endsWith("/api/genie/confirm")) bodies.push(request.postDataJSON());
    if (request.url().endsWith("/api/orders")) throw new Error("The page called /api/orders.");
  });
  return bodies;
}

export const confirmButton = (page: Page) =>
  page.getByRole("button", { name: "Confirm and order" });

/** On a phone the cart is behind a button. */
export async function openCart(page: Page) {
  const button = page.getByRole("button", { name: /in your cart|Cart is empty/ });
  if (await button.isVisible()) await button.click();
}
