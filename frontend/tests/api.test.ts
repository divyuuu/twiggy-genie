import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, get, isWaking, send, stream } from "@/lib/api";
import { clearToken, readToken, saveToken } from "@/lib/session";
import { event, fakeServer, json, refusal, streamed, wakingPage } from "./fake-server";

let server: ReturnType<typeof fakeServer>;
beforeEach(() => {
  vi.useFakeTimers();
  server = fakeServer();
  saveToken("my-token");
});
afterEach(() => {
  expect(server.problems).toEqual([]);
  clearToken();
  vi.useRealTimers();
});

const failure = async (promise: Promise<unknown>) => {
  const error = await promise.then(
    () => null,
    (caught) => caught,
  );
  expect(error).toBeInstanceOf(ApiError);
  return error as ApiError;
};

describe("a request", () => {
  it("sends the token in a header and never in the address", async () => {
    server.always("GET /api/cart", json({ items: [] }));
    await get("/api/cart");
    expect(server.sent[0].headers.get("authorization")).toBe("Bearer my-token");
    expect(server.sent[0].path).not.toContain("my-token");
  });

  it("keeps the code, message and details of an error", async () => {
    server.always(
      "POST /api/genie/confirm",
      refusal(429, "RATE_LIMITED", "Too many messages.", { retry_after_seconds: 34 }),
    );
    const error = await failure(send("POST", "/api/genie/confirm", {}));
    expect(error.code).toBe("RATE_LIMITED");
    expect(error.message).toBe("Too many messages.");
    expect(error.details.retry_after_seconds).toBe(34);
  });

  it("logs out when the token is not valid any more", async () => {
    server.always("GET /api/cart", refusal(401, "UNAUTHENTICATED", "Expired."));
    expect((await failure(get("/api/cart"))).code).toBe("UNAUTHENTICATED");
    expect(readToken()).toBeNull();
  });

  it("does not log out for a wrong password", async () => {
    server.always("POST /api/auth/login", refusal(401, "INVALID_CREDENTIALS", "Wrong."));
    expect((await failure(send("POST", "/api/auth/login", {}))).code).toBe("INVALID_CREDENTIALS");
    expect(readToken()).toBe("my-token");
  });

  it("does not log out because an old request fails after a new login", async () => {
    server.always("GET /api/cart", async () => {
      saveToken("new-token");
      return refusal(401, "UNAUTHENTICATED", "Expired.");
    });
    await failure(get("/api/cart"));
    expect(readToken()).toBe("new-token");
  });
});

describe("a server that is still waking up", () => {
  it("is asked again until it answers, and its HTML page is never read as JSON", async () => {
    server.next("GET /api/cart", wakingPage(), new TypeError("Failed to fetch"));
    server.always("GET /api/cart", json({ total: 5 }));
    const answer = get("/api/cart");
    await vi.advanceTimersByTimeAsync(10_000);
    expect(await answer).toEqual({ total: 5 });
    expect(server.sent).toHaveLength(3);
  });

  it("is given up on after a while, with an error a person can read", async () => {
    server.always("GET /api/cart", wakingPage);
    const error = failure(get("/api/cart"));
    await vi.advanceTimersByTimeAsync(200_000);
    expect((await error).code).toBe("UNREACHABLE");
    expect((await error).message).not.toMatch(/JSON|token|html/i);
  });

  it("never gets a POST twice, because the first one may have worked", async () => {
    server.always("POST /api/orders/1/cancel", wakingPage);
    const error = failure(send("POST", "/api/orders/1/cancel"));
    await vi.advanceTimersByTimeAsync(200_000);
    expect((await error).code).toBe("UNREACHABLE");
    expect(server.sent).toHaveLength(1);
  });

  it("is not mistaken for a real answer when the page comes with a 200", async () => {
    const page = () => new Response("<html></html>", { headers: { "content-type": "text/html" } });
    server.always("POST /api/genie/messages", page);
    const events = stream("/api/genie/messages", { message: "hi" });
    expect((await failure(events.next())).code).toBe("UNREACHABLE");
  });

  it("shows as waking after a few seconds, and stops when the answer is there", async () => {
    let answer: (response: Response) => void = () => {};
    server.always("GET /api/cart", () => new Promise<Response>((done) => (answer = done)));
    const cart = get("/api/cart");
    await vi.advanceTimersByTimeAsync(1_000);
    expect(isWaking()).toBe(false);
    await vi.advanceTimersByTimeAsync(5_000);
    expect(isWaking()).toBe(true);
    answer(json({}));
    await cart;
    expect(isWaking()).toBe(false);
  });
});

it("streams the events of an answer", async () => {
  server.always("POST /api/genie/messages", streamed([event("text", { text: "Hi" })]));
  const names = [];
  for await (const item of stream("/api/genie/messages", { message: "hi" })) names.push(item.name);
  expect(names).toEqual(["text"]);
  expect(server.sent[0].body).toEqual({ message: "hi" });
});
