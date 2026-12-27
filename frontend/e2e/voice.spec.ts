import type { Page } from "@playwright/test";
import { confirmButton, expect, openGenie, say, test, watchConfirms } from "./helpers";

/** A microphone that hears what the test says, and a speaker that writes down what it reads. */
async function withVoice(page: Page) {
  await page.addInitScript(() => {
    const page = window as unknown as Record<string, unknown>;
    const readAloud: string[] = [];
    page.readAloud = readAloud;
    page.SpeechRecognition = page.webkitSpeechRecognition = class {
      onresult?: (event: unknown) => void;
      onerror?: (event: unknown) => void;
      onend?: () => void;
      start() {
        page.hear = (words: string) => this.onresult?.({ results: [[{ transcript: words }]] });
        page.finish = () => this.onend?.();
        page.fail = (error: string) => (this.onerror?.({ error }), this.onend?.());
      }
      abort() {
        this.onend?.();
      }
    };
    Object.defineProperty(window, "speechSynthesis", {
      value: { speak: (line: { text: string }) => readAloud.push(line.text), cancel: () => {} },
    });
  });
}
const call = (page: Page, name: string, words = "") =>
  page.evaluate(
    ([n, w]) => (window as unknown as Record<string, (words: string) => void>)[n](w),
    [name, words],
  );
const readAloud = (page: Page) =>
  page.evaluate(() => (window as unknown as { readAloud: string[] }).readAloud);

async function speak(page: Page, words: string) {
  await page.getByRole("button", { name: "Speak" }).click();
  await call(page, "hear", words);
  await call(page, "finish");
}
const box = (page: Page) => page.getByLabel("Message to Genie");
const send = (page: Page) => page.getByRole("button", { name: "Send" });

test("an order by voice waits for Send twice, and the yes follows the bill", async ({ page, request }) => {
  await withVoice(page);
  await openGenie(page, request);
  const confirms = watchConfirms(page);
  await speak(page, "One masala dosa, please");
  await expect(box(page)).toHaveValue("One masala dosa, please");
  await expect(page.getByText("You: One masala dosa, please")).toHaveCount(0); // Not sent yet.
  await send(page).click();
  await expect(confirmButton(page)).toBeEnabled();
  await expect.poll(async () => (await readAloud(page)).join(" ")).toMatch(/\d+ rupees.*Shall I place this order/);

  await page.getByRole("button", { name: "Stop reading aloud" }).click();
  await speak(page, "yes");
  await expect(page.getByRole("heading", { name: "Placed" })).toHaveCount(0); // Not sent yet.
  await send(page).click();
  await expect(page.getByRole("heading", { name: "Placed" })).toBeVisible();
  expect(confirms).toHaveLength(0); // The server read the yes in the message.
});

test("a typed message is answered without a sound", async ({ page, request }) => {
  await withVoice(page);
  await openGenie(page, request);
  await say(page, "One masala dosa, please");
  await expect(confirmButton(page)).toBeEnabled();
  expect(await readAloud(page)).toEqual([]);
});

test("a blocked microphone gets a plain sentence, and typing still works", async ({ page, request }) => {
  await withVoice(page);
  await openGenie(page, request);
  await page.getByRole("button", { name: "Speak" }).click();
  await expect(page.getByRole("button", { name: "Stop listening" })).toBeVisible();
  await call(page, "fail", "not-allowed");
  await expect(page.getByText(/Allow the microphone/)).toBeVisible();
  await say(page, "One masala dosa, please");
  await expect(confirmButton(page)).toBeEnabled();
  await expect(page.getByText(/Allow the microphone/)).toHaveCount(0);
});

test("the message box has room for both buttons, and the page may use the microphone", async ({ page, request }) => {
  await withVoice(page);
  await openGenie(page, request);
  for (const name of ["Speak", "Send"]) {
    const size = await page.getByRole("button", { name }).boundingBox();
    expect(Math.min(size!.width, size!.height)).toBeGreaterThanOrEqual(44);
  }
  expect((await box(page).boundingBox())!.height).toBeLessThan(60); // The hint fits on one line.
  const policy = (await page.request.get("/genie")).headers()["permissions-policy"];
  expect(policy).toContain("microphone=(self)");
  expect(policy).toContain("camera=()");
});

test("without speech recognition there is no microphone button", async ({ page, request }) => {
  await page.addInitScript(() => {
    for (const name of ["SpeechRecognition", "webkitSpeechRecognition"])
      Object.defineProperty(window, name, { value: undefined });
  });
  await openGenie(page, request);
  await expect(send(page)).toBeVisible();
  await expect(page.getByRole("button", { name: "Speak" })).toHaveCount(0);
});
