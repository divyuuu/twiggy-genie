/** Reads server-sent events from a fetch() body. EventSource cannot send a POST or a token. */
import type { GenieEvent } from "@/lib/types";

/** Yields each complete event. Throws if the connection breaks or goes silent. */
export async function* readEvents(
  body: ReadableStream<Uint8Array>,
  silenceMs = 45_000, // The server sends a comment every 15 seconds.
): AsyncGenerator<GenieEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await soon(reader.read(), silenceMs);
      if (done) return; // Whatever is left in the buffer is only half an event.
      // "stream" keeps the first half of a letter until the rest arrives.
      buffer += decoder.decode(value, { stream: true }).replaceAll("\r", "");
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() ?? "";
      for (const block of blocks) {
        const event = parse(block);
        if (event) yield event;
      }
    }
  } finally {
    reader.cancel().catch(() => {});
  }
}

function parse(block: string): GenieEvent | null {
  let name = "";
  let data = "";
  for (const line of block.split("\n")) {
    if (line.startsWith("event: ")) name = line.slice(7);
    if (line.startsWith("data: ")) data += line.slice(6);
  }
  return name && data ? ({ name, data: JSON.parse(data) } as GenieEvent) : null;
}

async function soon<T>(promise: Promise<T>, ms: number): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const silence = new Promise<never>((_, reject) => {
    timer = setTimeout(() => reject(new Error("The connection went silent.")), ms);
  });
  try {
    return await Promise.race([promise, silence]);
  } finally {
    clearTimeout(timer);
  }
}
