import { API, confirmButton, expect, openCart, openGenie, say, test, watchConfirms } from "./helpers";

const newUser = () => `test-${crypto.randomUUID()}@example.com`;

test("a new user signs up, orders with Confirm, tracks the order and cancels it", async ({ page, context }) => {
  await context.grantPermissions(["geolocation"]);
  await context.setGeolocation({ latitude: 12.978, longitude: 77.64 });
  await page.goto("/signup");
  await page.getByLabel("Email").fill(newUser());
  await page.getByLabel("Password").fill("correct horse");
  await page.getByRole("button", { name: "Sign up" }).click();

  await page.getByText("Veg", { exact: true }).click();
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByText("peanuts").click();
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByLabel("City").selectOption("Bengaluru");
  await page.getByLabel("Area").fill("Indiranagar");
  await page.getByLabel("PIN code").fill("560038");
  await page.getByLabel("House and street").fill("12, 100 Feet Road");
  await page.getByRole("button", { name: "Use my location" }).click();
  await page.getByText("Got it").waitFor();
  await page.getByRole("button", { name: "Meet Genie" }).click();

  const confirms = watchConfirms(page);
  await say(page, "One masala dosa, please");
  await expect(page.getByRole("region", { name: "Order preview" })).toContainText("Indiranagar");
  expect(confirms).toHaveLength(0);
  await confirmButton(page).click();

  await expect(page.getByRole("heading", { name: "Placed" })).toBeVisible();
  expect(confirms).toHaveLength(1);
  await page.getByRole("button", { name: "Cancel order" }).click();
  await page.getByRole("button", { name: "Yes, cancel it" }).click();
  await expect(page.getByRole("heading", { name: "Cancelled" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Cancel order" })).toHaveCount(0);
});

test("a double click on Confirm sends one request and shows one order", async ({ page, request }) => {
  await openGenie(page, request);
  const confirms = watchConfirms(page);
  await say(page, "One masala dosa, please");
  await expect(confirmButton(page)).toBeEnabled();
  await confirmButton(page).dblclick({ noWaitAfter: true });
  await expect(page.getByRole("heading", { name: "Placed" })).toHaveCount(1);
  expect(confirms).toHaveLength(1);
});

test("a preview stays open after a reload, and an order stays there too", async ({ page, request }) => {
  await openGenie(page, request);
  await say(page, "One masala dosa, please");
  await expect(confirmButton(page)).toBeEnabled();
  await page.reload();
  await expect(confirmButton(page)).toBeEnabled();
  await confirmButton(page).click();
  await expect(page.getByRole("heading", { name: "Placed" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: /Placed|Accepted/ })).toBeVisible();
  await expect(confirmButton(page)).toHaveCount(0);
});

test("a reload in the middle of an answer shows it once, but closes its preview", async ({ page, request }) => {
  await openGenie(page, request);
  await say(page, "One masala dosa, please");
  await page.getByText(/Searching for|Found masala dosa/).first().waitFor();
  await page.reload();
  // This preview never reached the page, so the server accepts no yes for it.
  await expect(page.getByText("This preview is closed, so it cannot be ordered.")).toBeVisible();
  await expect(page.getByText("You: One masala dosa, please")).toHaveCount(1);
  await page.getByRole("button", { name: "Show me a new one" }).click();
  await expect(confirmButton(page)).toBeEnabled();
});

test("a yes with a change closes the first bill and shows a new one", async ({ page, request }) => {
  await openGenie(page, request);
  const confirms = watchConfirms(page);
  await say(page, "One masala dosa, please");
  await expect(confirmButton(page)).toBeEnabled();
  await say(page, "Yes, but make it three");
  await expect(page.getByText(/Earlier preview: 1 dish/)).toBeVisible();
  await expect(page.getByRole("region", { name: "Order preview" })).toContainText("3 ×");
  await expect(page.getByRole("heading", { name: "Placed" })).toHaveCount(0);
  expect(confirms).toHaveLength(0);
});

test("a large order above the budget needs a second yes", async ({ page, request }) => {
  await openGenie(page, request, { budget: 500 });
  const confirms = watchConfirms(page);
  await say(page, "Twelve idli sambar");
  await confirmButton(page).click();
  await expect(page.getByRole("heading", { name: "Not ordered yet" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Placed" })).toHaveCount(0);
  expect(confirms[0].approve).toEqual([]);
  await page.getByRole("button", { name: /Yes, order for/ }).click();
  await expect(page.getByRole("heading", { name: "Placed" })).toBeVisible();
  expect(confirms).toHaveLength(2);
  expect([...confirms[1].approve].sort()).toEqual(["high_value", "over_budget"]);
});

test("a cart that changed elsewhere gets a new bill instead of an order", async ({ page, request }) => {
  const token = await openGenie(page, request);
  await say(page, "One masala dosa, please");
  await expect(confirmButton(page)).toBeEnabled();
  // The same user changes the cart on another device.
  const headers = { Authorization: `Bearer ${token}` };
  const cart = await (await request.get(`${API}/api/cart`, { headers })).json();
  const url = `${API}/api/cart/items/${cart.items[0].dish_id}`;
  expect((await request.patch(url, { headers, data: { quantity: 2 } })).ok()).toBe(true);

  await confirmButton(page).click();
  await expect(page.getByRole("region", { name: "Order preview" })).toContainText("2 ×");
  await expect(confirmButton(page)).toBeEnabled();
  await expect(page.getByRole("heading", { name: "Placed" })).toHaveCount(0);
});

test("a tab with an old question cannot order, and catches up", async ({ page, request }) => {
  const token = await openGenie(page, request);
  await say(page, "One masala dosa, please");
  await expect(confirmButton(page)).toBeEnabled();
  // The same user writes something else in another tab.
  const headers = { Authorization: `Bearer ${token}` };
  const other = await request.post(`${API}/api/genie/messages`, { headers, data: { message: "wait" } });
  expect(await other.text()).toContain("event: done");

  await confirmButton(page).click();
  await expect(page.getByText("This preview is not waiting for a yes any more.")).toBeVisible();
  await expect(page.getByText("You: wait")).toBeVisible();
  await expect(confirmButton(page)).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Placed" })).toHaveCount(0);
});

test("an allergen from the chat becomes a chip that only the user can clear", async ({ page, request }) => {
  await openGenie(page, request);
  await say(page, "I can't have dairy");
  await expect(page.getByText("Noted, no dairy").first()).toBeVisible();
  // The same dish can cost less elsewhere, so each one names its restaurant.
  await expect(page.getByRole("list", { name: "Dishes found" })).toContainText("Chaat Hub 1");
  await openCart(page);
  await page.getByRole("button", { name: "Stop avoiding dairy" }).click();
  await page.getByRole("button", { name: "Keep avoiding" }).click();
  await expect(page.getByRole("button", { name: "Stop avoiding dairy" })).toBeFocused();
  await page.getByRole("button", { name: "Stop avoiding dairy" }).click();
  await page.getByRole("button", { name: "Yes, allow dairy" }).click();
  await expect(page.getByRole("button", { name: "Stop avoiding dairy" })).toHaveCount(0);
});

test("clearing a chat allergen does not promise too much when the profile has it too", async ({ page, request }) => {
  await openGenie(page, request, { allergens: ["dairy"] });
  await say(page, "I can't have dairy");
  await expect(page.getByText("Noted, no dairy").first()).toBeVisible();
  await openCart(page);
  await page.getByRole("button", { name: "Stop avoiding dairy" }).click();
  await expect(page.getByText("Clear this from the chat? Your profile still avoids dairy.")).toBeVisible();
  await page.getByRole("button", { name: "Yes, clear it" }).click();
  await expect(page.getByText("No dairy, from chat")).toHaveCount(0);
  await expect(page.getByRole("link", { name: "No dairy, from your profile" })).toBeVisible();
});

test("a dish with an allergen from the profile is blocked, with the reason", async ({ page, request }) => {
  await openGenie(page, request);
  await say(page, "Add lemon rice");
  await expect(page.getByText("Blocked: it contains peanuts")).toBeVisible();
});
