import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useOrder } from "@/hooks/use-order";
import { clearToken, saveToken } from "@/lib/session";
import type { Order } from "@/lib/types";
import { event, fakeServer, json, refusal, wakingPage } from "./fake-server";
import { order } from "./samples";

const EVENTS = "GET /api/orders/order-1/events";
const ORDER = "GET /api/orders/order-1";

let server: ReturnType<typeof fakeServer>;
beforeEach(() => {
  vi.useFakeTimers();
  server = fakeServer();
  letRequestsBeAborted();
  saveToken("my-token");
});
afterEach(() => {
  cleanup();
  expect(server.problems).toEqual([]);
  clearToken();
  vi.useRealTimers();
});

/** As a real browser does: a request that was aborted fails, also while its answer is read. */
let signals: (AbortSignal | null | undefined)[];
function letRequestsBeAborted() {
  signals = [];
  lines = [];
  const answer = fetch;
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    init.signal?.throwIfAborted();
    signals.push(init.signal);
    const response = await answer(url, init);
    init.signal?.addEventListener("abort", () => lines.forEach((line) => line.breaks()));
    return response;
  });
}

/** An open stream. The test decides what the server sends, and when. */
let lines: ReturnType<typeof line>[] = [];
function line() {
  let controller: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({ start: (given) => void (controller = given) });
  const quietly = (work: () => void) => {
    try {
      work();
    } catch {
      // Already closed by the other side.
    }
  };
  return {
    response: new Response(body, { headers: { "content-type": "text/event-stream" } }),
    sends: (latest: Order) =>
      act(async () => controller.enqueue(new TextEncoder().encode(event("order", latest)))),
    pings: () => act(async () => controller.enqueue(new TextEncoder().encode(": ping\n\n"))),
    ends: () => act(async () => quietly(() => controller.close())),
    breaks: () => quietly(() => controller.error(new TypeError("network error"))),
  };
}

function openLine() {
  const opened = line();
  lines = [opened];
  server.next(EVENTS, opened.response);
  return opened;
}

const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

async function show(snapshot = order(), isLive = true) {
  const { result, unmount, rerender } = renderHook((live: boolean) => useOrder(snapshot, live), {
    initialProps: isLive,
  });
  await wait(0);
  return {
    get status() {
      return result.current[0].status;
    },
    set: (latest: Order) => act(async () => result.current[1](latest)),
    setLive: async (live: boolean) => {
      rerender(live);
      await wait(0);
    },
    unmount,
  };
}

const accepted = order({ status: "ACCEPTED" });
const preparing = order({ status: "PREPARING", can_cancel: false });
const delivered = order({ status: "DELIVERED", can_cancel: false });
const cancelled = order({ status: "CANCELLED", can_cancel: false });

describe("an open stream", () => {
  it("shows every change as it arrives, and asks for nothing else", async () => {
    const stream = openLine();
    const card = await show();
    await stream.sends(accepted);
    expect(card.status).toBe("ACCEPTED");
    for (let quiet = 0; quiet < 4; quiet++) {
      await wait(15_000);
      await stream.pings();
    }
    await stream.sends(preparing);
    expect(card.status).toBe("PREPARING");
    expect(server.sent).toHaveLength(1);
  });

  it("sends the token in a header and never in the address", async () => {
    openLine();
    await show();
    expect(server.sent[0].headers.get("authorization")).toBe("Bearer my-token");
    expect(server.sent[0].path).toBe("/api/orders/order-1/events");
  });

  it.each([delivered, cancelled])("is not followed by a question when the order is over", async (last) => {
    const stream = openLine();
    const card = await show();
    await stream.sends(last);
    await stream.ends();
    await wait(60_000);
    expect(card.status).toBe(last.status);
    expect(server.sent).toHaveLength(1);
  });
});

describe("without a stream", () => {
  it.each([
    ["the server refuses it", () => refusal(500, "INTERNAL", "Sorry.")],
    ["the server is waking up", () => wakingPage()],
    ["the browser is offline", () => new TypeError("Failed to fetch")],
    ["the answer is not a stream", () => json({})],
  ])("asks every 5 seconds when %s", async (_, answer) => {
    server.next(EVENTS, answer());
    server.next(ORDER, json(order()), json(accepted), json(delivered));
    const card = await show();
    expect(card.status).toBe("PLACED");
    expect(server.calls(ORDER)).toHaveLength(1);
    await wait(4_900);
    expect(server.calls(ORDER)).toHaveLength(1);
    await wait(100);
    expect(card.status).toBe("ACCEPTED");
    await wait(5_000);
    expect(card.status).toBe("DELIVERED");
    await wait(60_000);
    expect(server.calls(ORDER)).toHaveLength(3);
    expect(server.calls(EVENTS)).toHaveLength(1);
  });

  it.each(["ends", "breaks"] as const)("asks when the stream %s too early", async (stops) => {
    const stream = openLine();
    const card = await show();
    await stream.sends(accepted);
    server.next(ORDER, json(preparing));
    server.always(ORDER, json(delivered));
    await act(async () => stream[stops]());
    await wait(0);
    expect(card.status).toBe("PREPARING");
    await wait(5_000);
    expect(card.status).toBe("DELIVERED");
  });

  it("asks when the stream goes silent, even without a ping", async () => {
    openLine();
    const card = await show();
    server.always(ORDER, json(delivered));
    await wait(44_000);
    expect(server.calls(ORDER)).toHaveLength(0);
    await wait(1_000);
    expect(card.status).toBe("DELIVERED");
  });

  it("goes on asking after a question that failed", async () => {
    server.next(EVENTS, new TypeError("Failed to fetch"));
    server.next(ORDER, refusal(500, "INTERNAL", "Sorry."), json(accepted));
    server.always(ORDER, json(accepted));
    const card = await show();
    expect(card.status).toBe("PLACED");
    await wait(5_000);
    expect(card.status).toBe("ACCEPTED");
  });
});

describe("everything stops", () => {
  it("when the card goes away while the stream is open", async () => {
    openLine();
    const card = await show();
    card.unmount();
    await wait(60_000);
    expect(signals[0]?.aborted).toBe(true);
    expect(server.sent).toHaveLength(1);
  });

  it("when the card goes away between two questions", async () => {
    server.next(EVENTS, new TypeError("Failed to fetch"));
    server.always(ORDER, json(accepted));
    const card = await show();
    card.unmount();
    await wait(60_000);
    expect(server.calls(ORDER)).toHaveLength(1);
  });

  it("when the card goes away while the server cannot be reached", async () => {
    server.always(EVENTS, new TypeError("Failed to fetch"));
    server.always(ORDER, new TypeError("Failed to fetch"));
    const card = await show();
    await wait(4_000);
    const asked = server.sent.length;
    card.unmount();
    await wait(60_000);
    expect(server.sent).toHaveLength(asked);
  });

  it("when the user cancels in the card", async () => {
    openLine();
    const card = await show();
    await card.set(cancelled);
    await wait(60_000);
    expect(signals[0]?.aborted).toBe(true);
    expect(card.status).toBe("CANCELLED");
    expect(server.sent).toHaveLength(1);
  });

  it("when a newer card of the same order takes over", async () => {
    openLine();
    const card = await show();
    await card.setLive(false);
    await wait(60_000);
    expect(signals[0]?.aborted).toBe(true);
    expect(server.sent).toHaveLength(1);
  });

  it.each([
    [delivered, true],
    [cancelled, true],
    [order(), false],
  ])("before it starts, for an order that is over or a card that is not live", async (snapshot, isLive) => {
    await show(snapshot, isLive);
    await wait(60_000);
    expect(server.sent).toEqual([]);
  });
});
