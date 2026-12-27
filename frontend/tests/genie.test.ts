import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useGenie } from "@/hooks/use-genie";
import { type Chat, EMPTY, openQuestion, type Turn, visibleText } from "@/lib/chat";
import { clearToken, saveToken } from "@/lib/session";
import type { Question, SavedChat } from "@/lib/types";
import { event, fakeServer, json, refusal, streamed, wakingPage } from "./fake-server";
import {
  asks,
  cart,
  EMPTY_CART,
  order,
  preview,
  saved,
  savedPreview,
  SECOND_QUESTION,
  SUMMARY,
} from "./samples";

const MESSAGES = "POST /api/genie/messages";
const CONFIRM = "POST /api/genie/confirm";
const CHAT = "GET /api/genie/chat";

let server: ReturnType<typeof fakeServer>;
beforeEach(() => {
  server = fakeServer();
  saveToken("my-token");
  server.always("GET /api/cart", json(EMPTY_CART));
});
afterEach(() => {
  expect(server.problems).toEqual([]);
  // Orders are placed only through /api/genie/confirm.
  expect(server.sent.filter((s) => s.method === "POST" && s.path === "/api/orders")).toEqual([]);
  cleanup();
  clearToken();
  vi.useRealTimers();
});

async function open(chat: SavedChat = saved()) {
  server.next(CHAT, json(chat));
  const { result } = renderHook(() => useGenie());
  await waitFor(() => expect(result.current.ready).toBe(true));
  const genie = {
    get now() {
      return result.current;
    },
    get turns() {
      return result.current.chat.turns;
    },
    get last() {
      return this.turns[this.turns.length - 1];
    },
    /** What the button on the newest card would send, or null while it is off. */
    get button(): Question | null {
      return this.last ? openQuestion(result.current.chat, this.last) : null;
    },
    say: (text: string) => act(() => result.current.sendMessage(text)),
    press: (question: Question) => act(() => result.current.confirm(question)),
  };
  return genie;
}

const text = (value: string) => event("text", { text: value });
const done = (waiting_for: Question | null = null) => event("done", { waiting_for });
const showsPreview = (id = "id-1") =>
  streamed([
    text("Found it."),
    event("cart", cart()),
    event("preview", preview(id)),
    text(`\n\n${SUMMARY}`),
    done(asks(id)),
  ]);
const placesOrder = () =>
  streamed([event("order", order()), text("Order placed!"), event("cart", EMPTY_CART), done()]);

describe("the Confirm button", () => {
  it("is off until the answer is complete, then sends exactly the open id", async () => {
    const genie = await open();
    let finish = () => {};
    const waits = new Promise<void>((resolve) => (finish = resolve));
    server.next(MESSAGES, () => {
      const encoder = new TextEncoder();
      const body = new ReadableStream<Uint8Array>({
        async start(controller) {
          controller.enqueue(encoder.encode(event("preview", preview())));
          await waits;
          controller.enqueue(encoder.encode(done(asks())));
          controller.close();
        },
      });
      return new Response(body, { headers: { "content-type": "text/event-stream" } });
    });
    let sending = Promise.resolve();
    act(() => {
      sending = genie.now.sendMessage("two masala dosas");
    });
    await waitFor(() => expect(genie.last?.card?.type).toBe("preview"));
    expect(genie.button).toBeNull();
    finish();
    await act(() => sending);
    expect(genie.button).toEqual(asks("id-1"));

    server.next(CONFIRM, placesOrder());
    await genie.press(genie.button!);
    expect(server.calls(CONFIRM).map((s) => s.body)).toEqual([
      { confirmation_id: "id-1", approve: [] },
    ]);
    expect(genie.last.card?.type).toBe("order");
    expect(genie.button).toBeNull();
  });

  it("sends one request for a double click", async () => {
    const genie = await open(savedPreview());
    const question = genie.button!;
    server.next(CONFIRM, placesOrder());
    await act(async () => {
      await Promise.all([genie.now.confirm(question), genie.now.confirm(question)]);
    });
    expect(server.calls(CONFIRM)).toHaveLength(1);
    // Nor for a third click, when everything is over.
    await genie.press(question);
    expect(server.calls(CONFIRM)).toHaveLength(1);
  });

  it("is off for an old preview, and an old id is never sent", async () => {
    const genie = await open();
    server.next(MESSAGES, showsPreview("id-1"), showsPreview("id-2"));
    await genie.say("two masala dosas");
    const old = genie.button!;
    await genie.say("yes, but make it three");
    const { chat } = genie.now;
    expect(openQuestion(chat, chat.turns[0])).toBeNull();
    expect(genie.button).toEqual(asks("id-2"));
    await genie.press(old);
    expect(server.calls(CONFIRM)).toHaveLength(0);
  });

  it("is off while another message is on its way", async () => {
    const genie = await open(savedPreview());
    const question = genie.button!;
    server.next(MESSAGES, streamed([text("Sure."), done()]));
    await act(async () => {
      await Promise.all([genie.now.sendMessage("wait"), genie.now.confirm(question)]);
    });
    expect(server.calls(CONFIRM)).toHaveLength(0);
    expect(genie.button).toBeNull();
  });

  it("asks a second time, and names what the user approves", async () => {
    const genie = await open(savedPreview());
    const needed = { confirmation_id: "id-1", approvals: ["over_budget"], total: 686, budget: 500 };
    const second = asks("id-1", ["over_budget"]);
    server.next(
      CONFIRM,
      streamed([event("approval", needed), text(SECOND_QUESTION), done(second)]),
      placesOrder(),
    );
    await genie.press(genie.button!);
    // The first card has the same id, but its button must not answer the second question.
    const { chat } = genie.now;
    expect(openQuestion(chat, chat.turns[0])).toBeNull();
    expect(genie.button).toEqual(second);
    expect(visibleText(genie.last)).toBe("");
    await genie.press(second);
    expect(server.calls(CONFIRM).map((s) => s.body)).toEqual([
      { confirmation_id: "id-1", approve: [] },
      { confirmation_id: "id-1", approve: ["over_budget"] },
    ]);
  });

  it("works after a reload while a preview is open", async () => {
    const genie = await open(savedPreview("id-9"));
    expect(genie.last.card?.type).toBe("preview");
    server.next(CONFIRM, placesOrder());
    await genie.press(genie.button!);
    expect(server.calls(CONFIRM)[0].body).toEqual({ confirmation_id: "id-9", approve: [] });
  });

  it("is off after a reload if the preview is closed", async () => {
    const genie = await open(savedPreview("id-9", null));
    expect(genie.last.card?.type).toBe("preview");
    expect(genie.button).toBeNull();
  });

  it("shows the real state when the server says that the preview is closed", async () => {
    const genie = await open(savedPreview());
    server.next(CONFIRM, refusal(409, "CONFIRMATION_INVALID", "This preview is not waiting."));
    server.next(CHAT, json(savedPreview("id-1", null)));
    await genie.press(genie.button!);
    expect(genie.now.notice?.text).toBe("This preview is not waiting.");
    expect(genie.button).toBeNull();
    expect(server.calls(CONFIRM)).toHaveLength(1);
  });

  it("can ask again when nobody knows whether the order went through", async () => {
    const genie = await open(savedPreview());
    server.next(CONFIRM, streamed([text("I am not sure."), done(asks("id-1"))]));
    await genie.press(genie.button!);
    expect(genie.last.card).toBeNull();
    expect(genie.now.chat.question).toEqual(asks("id-1"));
    server.next(CONFIRM, placesOrder());
    await genie.press(genie.now.chat.question!);
    expect(genie.last.card?.type).toBe("order");
  });

  it("is off after the user clears an allergen, because the cart changed", async () => {
    const chat = savedPreview();
    server.next("GET /api/cart", json(cart({ extra_allergens: ["dairy"] })));
    const genie = await open(chat);
    server.next("DELETE /api/cart/allergens/dairy", json(cart()));
    await act(() => genie.now.clearAllergen("dairy"));
    expect(genie.now.chat.cart?.extra_allergens).toEqual([]);
    expect(genie.button).toBeNull();
  });
});

describe("the button of a card", () => {
  const turn = { id: 0, user: "", steps: [], text: "", card: { type: "preview", data: preview("id-1") } };
  const chat = (change: Partial<Chat>): Chat => ({ ...EMPTY, turns: [turn as Turn], ...change });
  const button = (state: Chat) => openQuestion(state, state.turns[0]);

  it("sends only the question that this card shows", () => {
    expect(button(chat({ question: asks("id-1") }))).toEqual(asks("id-1"));
    expect(button(chat({ question: asks("id-2") }))).toBeNull();
    expect(button(chat({ question: asks("id-1", ["over_budget"]) }))).toBeNull();
  });

  it("is off while Genie is answering, and on every card but the newest", () => {
    const question = asks("id-1");
    expect(button(chat({ question, answering: true }))).toBeNull();
    expect(button(chat({ question, turns: [turn as Turn, { ...turn, id: 1, card: null }] }))).toBeNull();
  });
});

describe("a lost connection", () => {
  const complete = saved({
    messages: [{ text: "a dosa", reply: "Here is your dosa.", card: null }],
  });

  it("in the middle of an answer loads what the server finished, and sends nothing twice", async () => {
    const genie = await open();
    server.next(MESSAGES, streamed([text("Here is"), "event: pre"], "break"));
    server.next(CHAT, json(complete));
    await genie.say("a dosa");
    expect(genie.turns).toHaveLength(1);
    expect(visibleText(genie.last)).toBe("Here is your dosa.");
    expect(server.calls(MESSAGES)).toHaveLength(1);
    expect(genie.now.draft).toBe("");
    expect(genie.now.chat.answering).toBe(false);
  });

  it("that just ends without a done event is noticed too", async () => {
    const genie = await open();
    server.next(MESSAGES, streamed([event("preview", preview())]));
    server.next(CHAT, json(savedPreview("id-1", null)));
    await genie.say("two masala dosas");
    expect(server.calls(CHAT)).toHaveLength(2); // When the page opened, and now.
    expect(genie.now.chat.answering).toBe(false);
    expect(genie.turns).toHaveLength(1);
    expect(genie.button).toBeNull();
  });

  it("after a complete answer changes nothing", async () => {
    const genie = await open();
    server.next(MESSAGES, streamed([event("preview", preview()), done(asks())], "break"));
    await genie.say("two masala dosas");
    expect(genie.button).toEqual(asks("id-1"));
    expect(server.calls(CHAT)).toHaveLength(1); // Only the first one, when the page opened.
  });

  it("waits while the server is still answering", async () => {
    const genie = await open();
    vi.useFakeTimers();
    server.next(MESSAGES, streamed([text("Here")], "break"));
    server.next(CHAT, json(saved({ busy: true })), json(saved({ busy: true })), json(complete));
    let sending = Promise.resolve();
    act(() => {
      sending = genie.now.sendMessage("a dosa");
    });
    await act(() => vi.advanceTimersByTimeAsync(100));
    expect(genie.now.chat.answering).toBe(true);
    expect(genie.last.user).toBe("a dosa");
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    await act(() => sending);
    expect(visibleText(genie.last)).toBe("Here is your dosa.");
    expect(genie.now.chat.answering).toBe(false);
  });

  it("during Confirm never sends the confirmation again by itself", async () => {
    const genie = await open(savedPreview());
    server.next(CONFIRM, new TypeError("Failed to fetch"));
    const placed = savedPreview("id-1", null);
    placed.messages.push({
      text: "Confirm",
      reply: "Order placed!",
      card: { type: "order", data: order() },
    });
    server.next(CHAT, json(placed));
    await genie.press(genie.button!);
    expect(server.calls(CONFIRM)).toHaveLength(1);
    expect(genie.last.card?.type).toBe("order");
  });
});

describe("a message the server did not take", () => {
  it("goes back to the text box after a 502 page", async () => {
    const genie = await open(savedPreview());
    server.next(MESSAGES, wakingPage());
    server.next(CHAT, json(savedPreview()));
    await genie.say("a dosa");
    expect(genie.now.draft).toBe("a dosa");
    expect(genie.turns).toHaveLength(1);
    expect(genie.now.notice?.text).toMatch(/not sent/i);
    // The preview from before is still the open question.
    expect(genie.button).toEqual(asks("id-1"));
  });

  it("goes back to the text box when Genie is busy, and the chat catches up", async () => {
    const genie = await open();
    server.next(MESSAGES, refusal(409, "BUSY", "Genie is still answering your last message."));
    server.next(CHAT, json(savedPreview()));
    await genie.say("a dosa");
    expect(genie.now.draft).toBe("a dosa");
    expect(genie.now.notice?.text).toMatch(/still answering/);
    expect(genie.last.user).toBe("two masala dosas");
  });

  it("goes back to the text box at the rate limit, and Confirm still works", async () => {
    const genie = await open(savedPreview());
    const wait = { retry_after_seconds: 34 };
    server.next(MESSAGES, refusal(429, "RATE_LIMITED", "Too many messages.", wait));
    await genie.say("a dosa");
    expect(genie.now.draft).toBe("a dosa");
    expect(genie.now.notice?.text).toBe("Too many messages.");
    expect(genie.now.notice!.retryAt! - Date.now()).toBeGreaterThan(30_000);
    expect(genie.turns).toHaveLength(1);
    server.next(CONFIRM, placesOrder());
    await genie.press(genie.button!);
    expect(genie.last.card?.type).toBe("order");
  });

  it("lets the user write again when the rate limit is over", async () => {
    const genie = await open();
    vi.useFakeTimers();
    const wait = { retry_after_seconds: 34 };
    server.next(MESSAGES, refusal(429, "RATE_LIMITED", "Too many messages.", wait));
    await genie.say("a dosa");
    await act(() => vi.advanceTimersByTimeAsync(33_000));
    expect(genie.now.notice?.retryAt).toBeDefined();
    await act(() => vi.advanceTimersByTimeAsync(2_000));
    expect(genie.now.notice).toBeNull();
  });
});

describe("what the user reads", () => {
  it("shows a preview once: as a card, not again as text", async () => {
    const genie = await open();
    server.next(MESSAGES, showsPreview());
    await genie.say("two masala dosas");
    expect(visibleText(genie.last)).toBe("Found it.");
  });

  it("does the same after a reload", async () => {
    const genie = await open(savedPreview());
    expect(visibleText(genie.last)).toBe("Found it.");
  });

  it("keeps the words of a plain answer, also when they look like a summary", async () => {
    const reply = "Not placed yet. The total is still open.";
    const genie = await open(saved({ messages: [{ text: "hi", reply, card: null }] }));
    expect(visibleText(genie.last)).toBe(reply);
  });

  it("shows each tool step as it starts and ends", async () => {
    const genie = await open();
    const step = { id: 1, tool: "search_restaurants" };
    server.next(
      MESSAGES,
      streamed([
        event("tool_start", { ...step, input: { query: "dosa" } }),
        event("tool_result", { ...step, ok: true, output: { total_restaurants: 3 } }),
        text("Found some."),
        done(),
      ]),
    );
    await genie.say("dosa");
    expect(genie.last.steps).toEqual([
      { ...step, at: 0, input: { query: "dosa" }, ok: true, output: { total_restaurants: 3 } },
    ]);
  });

  it("does not send an empty message", async () => {
    const genie = await open();
    await genie.say("   ");
    expect(server.calls(MESSAGES)).toHaveLength(0);
  });
});
