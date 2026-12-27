/**
 * The user's token. It stays in this browser and is sent only to our own API.
 * Every open tab notices a login or logout at once.
 */
import { useSyncExternalStore } from "react";

const KEY = "genie-token";
const listeners = new Set<() => void>();
let withoutStorage: string | null = null; // Some browsers block localStorage.

export function readToken(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return withoutStorage;
  }
}

export function saveToken(token: string): void {
  store(token);
}

export function clearToken(): void {
  store(null);
}

function store(token: string | null) {
  withoutStorage = token;
  try {
    if (token) localStorage.setItem(KEY, token);
    else localStorage.removeItem(KEY);
  } catch {
    // The copy above still works until the page closes.
  }
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  window.addEventListener("storage", listener); // A change in another tab.
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

/** The token, null when logged out, or undefined while the page is still loading. */
export function useToken(): string | null | undefined {
  return useSyncExternalStore(subscribe, readToken, () => undefined);
}
