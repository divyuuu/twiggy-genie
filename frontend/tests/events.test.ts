import { describe, expect, it } from "vitest";
import { readEvents } from "@/lib/events";
import type { GenieEvent } from "@/lib/types";
import { bytes, event } from "./fake-server";

async function collect(body: ReadableStream<Uint8Array>, silenceMs?: number) {
  const events: GenieEvent[] = [];
  let error: unknown = null;
  try {
    for await (const item of readEvents(body, silenceMs)) events.push(item);
  } catch (caught) {
    error = caught;
  }
  return { events, error };
}

const TWO = event("text", { text: "नमस्ते, Rs 250\nok" }) + event("done", { waiting_for: null });
const EXPECTED = [
  { name: "text", data: { text: "नमस्ते, Rs 250\nok" } },
  { name: "done", data: { waiting_for: null } },
];

describe("the stream reader", () => {
  it("reads several events from one chunk", async () => {
    expect(await collect(bytes([TWO]))).toEqual({ events: EXPECTED, error: null });
  });

  it("reads an event that is split at any byte, even inside a letter", async () => {
    const all = new TextEncoder().encode(TWO);
    for (let cut = 1; cut < all.length; cut++) {
      const { events } = await collect(bytes([all.slice(0, cut), all.slice(cut)]));
      expect(events, `cut at ${cut}`).toEqual(EXPECTED);
    }
  });

  it("reads one byte at a time", async () => {
    const all = new TextEncoder().encode(TWO);
    const { events } = await collect(bytes([...all].map((byte) => new Uint8Array([byte]))));
    expect(events).toEqual(EXPECTED);
  });

  it("skips comments, which only keep the connection open", async () => {
    const { events, error } = await collect(bytes([": ping\n\n", TWO, ": ping\n\n"]));
    expect({ events, error }).toEqual({ events: EXPECTED, error: null });
  });

  it("understands Windows line endings", async () => {
    const { events } = await collect(bytes([TWO.replaceAll("\n", "\r\n")]));
    expect(events).toEqual(EXPECTED);
  });

  it("gives what arrived before a break, and never half an event", async () => {
    const half = event("preview", { confirmation_id: "abc" }).slice(0, 30);
    const { events, error } = await collect(bytes([TWO, half], "break"));
    expect(events).toEqual(EXPECTED);
    expect(error).toBeInstanceOf(Error);
  });

  it("never gives half an event when the stream just ends", async () => {
    const { events } = await collect(bytes([TWO, event("text", { text: "x" }).trimEnd()]));
    expect(events).toEqual(EXPECTED);
  });

  it("gives up on a connection that went silent", async () => {
    const { events, error } = await collect(bytes([TWO], "hang"), 30);
    expect(events).toEqual(EXPECTED);
    expect(error).toBeInstanceOf(Error);
  });
});
