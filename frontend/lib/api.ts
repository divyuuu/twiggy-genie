/** Every request to the backend. The browser calls it directly, never through Vercel. */
import { useSyncExternalStore } from "react";
import { readEvents } from "@/lib/events";
import { clearToken, readToken } from "@/lib/session";
import type { ErrorBody, GenieEvent } from "@/lib/types";

const API_URL = process.env.NEXT_PUBLIC_API_URL;
const RETRY_MS = 3_000;
const GIVE_UP_MS = 90_000; // A sleeping server needs about a minute.
const SLOW_MS = 4_000;

/** An error the backend explains, or UNREACHABLE when there was no usable answer. */
export class ApiError extends Error {
  constructor(
    readonly code: string,
    message: string,
    readonly details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

const unreachable = () =>
  new ApiError("UNREACHABLE", "We could not reach the kitchen. Check your connection and try again.");

/**
 * Asks again while the server is waking up. Reading something twice changes nothing.
 * With a signal, the caller can stop it.
 */
export async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  const stopWatch = watchForSlowness();
  const giveUpAt = Date.now() + GIVE_UP_MS;
  try {
    while (true) {
      try {
        return await readJson<T>(await request("GET", path, undefined, signal));
      } catch (error) {
        const again = codeOf(error) === "UNREACHABLE" && Date.now() < giveUpAt;
        if (!again || signal?.aborted) throw error;
        await new Promise((resolve) => setTimeout(resolve, RETRY_MS));
      }
    }
  } finally {
    stopWatch();
  }
}

/** Sends a change exactly once. If the answer is lost, it may still have worked. */
export async function send<T>(
  method: "POST" | "PUT" | "DELETE",
  path: string,
  body?: unknown,
): Promise<T> {
  return readJson<T>(await request(method, path, body));
}

/** Sends a message to Genie, once, and yields the events of the answer. */
export async function* stream(path: string, body: unknown): AsyncGenerator<GenieEvent> {
  yield* eventsOf(request("POST", path, body));
}

/** Yields what the server pushes about something, until the caller stops it with the signal. */
export async function* follow(path: string, signal: AbortSignal): AsyncGenerator<GenieEvent> {
  yield* eventsOf(request("GET", path, undefined, signal));
}

async function* eventsOf(answer: Promise<Response>): AsyncGenerator<GenieEvent> {
  const stopWatch = watchForSlowness();
  let response: Response;
  try {
    response = await answer;
  } finally {
    stopWatch();
  }
  if (!response.body || !isType(response, "text/event-stream")) throw unreachable();
  yield* readEvents(response.body);
}

/** Wakes a sleeping server before a request that must not be sent twice. */
export async function wakeUp(): Promise<void> {
  await get("/health");
}

export function codeOf(error: unknown): string {
  return error instanceof ApiError ? error.code : "UNREACHABLE";
}

export function messageOf(error: unknown): string {
  return error instanceof ApiError ? error.message : unreachable().message;
}

async function request(
  method: string,
  path: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<Response> {
  const token = readToken();
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
      signal,
    });
  } catch {
    throw unreachable(); // Offline, refused, or an answer that this page may not read.
  }
  if (response.ok) return response;
  const error = await readError(response);
  // Unless the user has logged in again in the meantime.
  if (error.code === "UNAUTHENTICATED" && token === readToken()) clearToken();
  throw error;
}

async function readJson<T>(response: Response): Promise<T> {
  if (!isType(response, "application/json")) throw unreachable();
  try {
    return await response.json();
  } catch {
    throw unreachable(); // The connection broke halfway.
  }
}

async function readError(response: Response): Promise<ApiError> {
  // While the server starts, Render answers with an HTML page. That is not JSON.
  if (!isType(response, "application/json")) return unreachable();
  const body = (await response.json().catch(() => null)) as { error?: ErrorBody } | null;
  if (!body?.error?.code) return unreachable();
  return new ApiError(body.error.code, body.error.message, body.error.details);
}

const isType = (response: Response, type: string) =>
  (response.headers.get("content-type") ?? "").startsWith(type);

// "Waking up" is shown while any request has been waiting for a few seconds.

const listeners = new Set<() => void>();
let slowRequests = 0;

function watchForSlowness(): () => void {
  let isSlow = false;
  const timer = setTimeout(() => {
    isSlow = true;
    count(1);
  }, SLOW_MS);
  return () => {
    clearTimeout(timer);
    if (isSlow) count(-1);
  };
}

function count(change: number) {
  slowRequests += change;
  listeners.forEach((listener) => listener());
}

export const isWaking = () => slowRequests > 0;

export function useIsWaking(): boolean {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    isWaking,
    () => false,
  );
}
