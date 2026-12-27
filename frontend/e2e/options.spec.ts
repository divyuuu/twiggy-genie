import type { Page } from "@playwright/test";
import { API, confirmButton, expect, openGenie, say, test, watchConfirms } from "./helpers";

const options = (page: Page) => page.getByRole("region", { name: "Options" }).getByRole("button");
const bill = (page: Page) => page.getByRole("region", { name: "Order preview" });

async function itemsInCart(page: Page) {
  return page.evaluate(async (api) => {
    const headers = { Authorization: `Bearer ${localStorage.getItem("genie-token")}` };
    return (await (await fetch(`${api}/api/cart`, { headers })).json()).items.length as number;
  }, API);
}

test("a dish without a restaurant shows options, and a tap leads to the bill", async ({ page, request }) => {
  await openGenie(page, request);
  const confirms = watchConfirms(page);
  await say(page, "Noodles for two");
  await expect(options(page)).toHaveCount(3);
  await expect(options(page).first()).toBeEnabled();
  await expect(page.getByText("You asked for 2.")).toBeVisible();
  await expect(page.getByText(/^Recommended: /)).toHaveCount(1);
  for (const option of await options(page).all()) {
    await expect(option).toContainText(/Noodles[^]*Rs.\d+ each[^]*★ \d\.\d[^]*\d+ minutes/);
    const box = await option.boundingBox();
    expect(box!.height).toBeGreaterThanOrEqual(44); // Large enough for a thumb.
  }
  expect(await itemsInCart(page)).toBe(0);

  const second = await options(page).nth(1).innerText();
  await options(page).nth(1).click();
  await expect(page.getByText("You: The second one")).toBeVisible();
  await expect(bill(page)).toContainText("2 ×");
  const place = (await bill(page).getByRole("heading").first().innerText()).trim();
  expect(second).toContain(place);
  expect(confirms).toHaveLength(0);
  await confirmButton(page).click();
  await expect(page.getByRole("heading", { name: "Placed" })).toBeVisible();
});

test("the first one, in words, is the first card", async ({ page, request }) => {
  await openGenie(page, request);
  await say(page, "Noodles for two");
  await expect(options(page).first()).toBeEnabled();
  const first = await options(page).first().innerText();
  await say(page, "the first one");
  await expect(bill(page)).toContainText("2 ×");
  expect(first).toContain((await bill(page).getByRole("heading").first().innerText()).trim());
  await expect(options(page)).toHaveCount(0);
});

test("a double tap adds the dish once, and options work after a reload", async ({ page, request }) => {
  await openGenie(page, request);
  let taps = 0;
  page.on("request", (sent) => {
    if (sent.method() === "POST" && sent.url().endsWith("/api/genie/choose")) taps++;
  });
  await say(page, "Noodles for two");
  await expect(options(page).first()).toBeEnabled();
  await page.reload();
  await expect(options(page)).toHaveCount(3);
  await options(page).first().dblclick({ noWaitAfter: true });
  await expect(bill(page)).toContainText("2 ×");
  expect(taps).toBe(1);
  expect(await itemsInCart(page)).toBe(1);
});

test("options say when choosing starts a new cart", async ({ page, request }) => {
  await openGenie(page, request);
  await say(page, "One masala dosa, please");
  await expect(confirmButton(page)).toBeEnabled();
  await say(page, "Noodles for two");
  await expect(page.getByText(/Choosing another restaurant starts a new cart/).last()).toBeVisible();
  await options(page).first().click();
  await expect(bill(page)).toContainText("Noodles");
  await expect(bill(page)).not.toContainText("Masala Dosa");
  expect(await itemsInCart(page)).toBe(1);
});

test("an option can be chosen with the keyboard only", async ({ page, request }) => {
  await openGenie(page, request);
  await say(page, "Noodles for two");
  await expect(options(page).first()).toBeEnabled();
  await options(page).nth(2).focus();
  await page.keyboard.press("Enter");
  await expect(bill(page)).toContainText("2 ×");
});
