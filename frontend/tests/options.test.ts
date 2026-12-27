import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { useGenie } from "@/hooks/use-genie";
import { type Chat, EMPTY, openChoice, openQuestion, type Turn, visibleText } from "@/lib/chat";
import { clearToken, saveToken } from "@/lib/session";
import type { SavedChat } from "@/lib/types";
import { event, fakeServer, json, refusal, streamed } from "./fake-server";
import { asks, choice, EMPTY_CART, OPTIONS_TEXT, preview, saved, SUMMARY } from "./samples";

const MESSAGES = "POST /api/genie/messages";
const CHOOSE = "POST /api/genie/choose";
const CHAT = "GET /api/genie/chat";

let server: ReturnType<typeof fakeServer>;
beforeEach(() => {
  server = fakeServer();
  saveToken("my-token");
  server.always("GET /api/cart", json(EMPTY_CART));
});
afterEach(() => {
  expect(server.problems).toEqual([]);
  cleanup();
  clearToken();
});

const isOpen = (id = "choice-1") => ({ kind: "choice" as const, choice_id: id });
const savedOptions = (waiting: SavedChat["waiting_for"] = isOpen()): SavedChat =>
  saved({
    messages: [
      { text: "noodles", reply: OPTIONS_TEXT, card: { type: "options", data: choice() } },
    ],
    waiting_for: waiting,
  });
const showsPreview = () =>
  streamed([
    event("preview", preview()),
    event("text", { text: SUMMARY }),
    event("done", { waiting_for: asks() }),
  ]);

async function open(chat: SavedChat = savedOptions()) {
  server.next(CHAT, json(chat));
  const { result } = renderHook(() => useGenie());
  await waitFor(() => expect(result.current.ready).toBe(true));
  return result;
}
const last = (chat: Chat) => chat.turns[chat.turns.length - 1];

describe("tapping an option", () => {
  it("sends exactly the open choice and the dish, and then shows the preview", async () => {
    const genie = await open(saved());
    server.next(
      MESSAGES,
      streamed([
        event("options", choice()),
        event("text", { text: OPTIONS_TEXT }),
        event("done", { waiting_for: isOpen() }),
      ]),
    );
    await act(() => genie.current.sendMessage("noodles"));
    const shown = openChoice(genie.current.chat, last(genie.current.chat))!;
    expect(shown).toEqual(choice());
    // The cards show the same words.
    expect(visibleText(last(genie.current.chat))).toBe("");

    server.next(CHOOSE, showsPreview());
    await act(() => genie.current.choose(shown, "D0002"));
    expect(server.calls(CHOOSE).map((sent) => sent.body)).toEqual([
      { choice_id: "choice-1", dish_id: "D0002" },
    ]);
    const { chat } = genie.current;
    expect(last(chat).user).toBe("The second one");
    expect(openQuestion(chat, last(chat))).toEqual(asks());
    expect(openChoice(chat, chat.turns[0])).toBeNull();
  });

  it("sends one request for a double tap", async () => {
    const genie = await open();
    server.next(CHOOSE, showsPreview());
    await act(async () => {
      await Promise.all([
        genie.current.choose(choice(), "D0001"),
        genie.current.choose(choice(), "D0002"),
      ]);
    });
    expect(server.calls(CHOOSE)).toHaveLength(1);
    await act(() => genie.current.choose(choice(), "D0001"));
    expect(server.calls(CHOOSE)).toHaveLength(1);
  });

  it("works after a reload, unless the options are closed", async () => {
    const genie = await open();
    expect(openChoice(genie.current.chat, last(genie.current.chat))).toEqual(choice());
    cleanup();
    const closed = await open(savedOptions(null));
    expect(openChoice(closed.current.chat, last(closed.current.chat))).toBeNull();
    await act(() => closed.current.choose(choice(), "D0001"));
    expect(server.calls(CHOOSE)).toHaveLength(0);
  });

  it("sends nothing for other options or an unknown dish", async () => {
    const genie = await open();
    await act(() => genie.current.choose(choice({ choice_id: "older" }), "D0001"));
    await act(() => genie.current.choose(choice(), "D9999"));
    expect(server.calls(CHOOSE)).toHaveLength(0);
  });

  it("catches up when the server says that the options are closed", async () => {
    const genie = await open();
    server.next(CHOOSE, refusal(409, "CHOICE_CLOSED", "These options are not open any more."));
    server.next(CHAT, json(savedOptions(null)));
    await act(() => genie.current.choose(choice(), "D0001"));
    expect(genie.current.notice?.text).toBe("These options are not open any more.");
    expect(openChoice(genie.current.chat, last(genie.current.chat))).toBeNull();
  });

  it("is possible again when another message was refused", async () => {
    const genie = await open();
    server.next(MESSAGES, refusal(429, "RATE_LIMITED", "Slow down."));
    await act(() => genie.current.sendMessage("hm"));
    expect(openChoice(genie.current.chat, last(genie.current.chat))).toEqual(choice());
  });
});

describe("the options", () => {
  const turn = { id: 0, user: "", steps: [], text: "", card: { type: "options", data: choice() } };
  const chat = (change: Partial<Chat>): Chat => ({ ...EMPTY, turns: [turn as Turn], ...change });

  it("never turn on the Confirm button", () => {
    const state = chat({ choiceId: "choice-1", question: asks("choice-1") });
    expect(openQuestion(state, state.turns[0])).toBeNull();
  });

  it("are off while Genie answers, and on every card but the newest", () => {
    const open = chat({ choiceId: "choice-1" });
    expect(openChoice(open, open.turns[0])).toEqual(choice());
    const busy = chat({ choiceId: "choice-1", answering: true });
    expect(openChoice(busy, busy.turns[0])).toBeNull();
    const older = chat({ choiceId: "choice-1", turns: [turn as Turn, { ...turn, id: 1, card: null }] });
    expect(openChoice(older, older.turns[0])).toBeNull();
  });
});
