/** A pretend backend: answers fetch() with what a test queued, and records every request. */
import { vi } from "vitest";

export type Sent = { method: string; path: string; body: unknown; headers: Headers };
type Answer = Response | Error | (() => Response | Error | Promise<Response>);

export const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });

export const refusal = (status: number, code: string, message: string, details = {}) =>
  json({ error: { code, message, hint: "", details } }, status);

/** What Render sends while the server is starting. */
export const wakingPage = () =>
  new Response("<!DOCTYPE html><html><body>502 Bad Gateway</body></html>", {
    status: 502,
    headers: { "content-type": "text/html; charset=utf-8" },
  });

export const event = (name: string, data: unknown) =>
  `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;

export function bytes(parts: (string | Uint8Array)[], end: "close" | "break" | "hang" = "close") {
  const encoder = new TextEncoder();
  const queue = parts.map((part) => (typeof part === "string" ? encoder.encode(part) : part));
  return new ReadableStream<Uint8Array>({
    pull(controller) {
      const next = queue.shift();
      if (next) controller.enqueue(next);
      else if (end === "close") controller.close();
      else if (end === "break") controller.error(new TypeError("network error"));
      else return new Promise(() => {});
    },
  });
}

export const streamed = (parts: string[], end?: "close" | "break" | "hang") =>
  new Response(bytes(parts, end), { headers: { "content-type": "text/event-stream" } });

export function fakeServer() {
  const sent: Sent[] = [];
  const queued = new Map<string, Answer[]>();
  const always = new Map<string, Answer>();
  const problems: string[] = [];

  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const { origin, pathname, search } = new URL(url);
    if (origin !== "https://api.test") throw new Error(`a request to ${origin}`);
    const call = `${init.method ?? "GET"} ${pathname}${search}`;
    sent.push({
      method: init.method ?? "GET",
      path: pathname + search,
      body: init.body ? JSON.parse(init.body as string) : undefined,
      headers: new Headers(init.headers),
    });
    const once = queued.get(call)?.shift();
    const answer = once ?? always.get(call);
    if (!answer) {
      // The app retries after an error, so also report it where the test can see it.
      problems.push(`no answer for ${call}`);
      throw new Error(`the test has no answer for ${call}`);
    }
    const result = typeof answer === "function" ? await answer() : answer;
    if (result instanceof Error) throw result;
    // A copy loses the last chunk when its stream breaks, so copy only what is used again.
    return once ? result : result.clone();
  });

  return {
    sent,
    /** Requests that the test did not expect. */
    problems,
    calls: (call: string) => sent.filter((s) => `${s.method} ${s.path}` === call),
    /** Answers for one call each, in this order. */
    next(call: string, ...answers: Answer[]) {
      queued.set(call, [...(queued.get(call) ?? []), ...answers]);
    },
    /** The answer when nothing is queued. */
    always(call: string, answer: Answer) {
      always.set(call, answer);
    },
  };
}
