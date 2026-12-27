"use client";

/** Connects the chat on the screen with the backend. The server's version always wins. */
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, codeOf, get, messageOf, send, stream } from "@/lib/api";
import { type Action, EMPTY, PICKED, reduce, sameQuestion } from "@/lib/chat";
import type { Cart, Choice, Question, SavedChat } from "@/lib/types";

const POLL_MS = 2_000;

export type Notice = {
  text: string;
  /** When the user may write again. The notice disappears by itself at that time. */
  retryAt?: number;
  /** The chat on the screen may be out of date. */
  canReload?: boolean;
};

export function useGenie() {
  // The ref is up to date at once, so the second click of a double click already sees the first.
  const current = useRef(EMPTY);
  const [chat, setChat] = useState(EMPTY);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [draft, setDraft] = useState("");
  const [ready, setReady] = useState(false);
  const [needsProfile, setNeedsProfile] = useState(false);

  const update = useCallback((action: Action) => {
    current.current = reduce(current.current, action);
    setChat(current.current);
  }, []);

  /** Load the chat, and wait while the server is still answering. Returns null if we cannot. */
  const load = useCallback(async (): Promise<SavedChat | null> => {
    try {
      while (true) {
        const [saved, cart] = await Promise.all([
          get<SavedChat>("/api/genie/chat"),
          get<Cart>("/api/cart"),
        ]);
        update({ type: "loaded", chat: saved, cart });
        setReady(true);
        if (!saved.busy) return saved;
        await new Promise((resolve) => setTimeout(resolve, POLL_MS));
      }
    } catch (error) {
      update({ type: "lost" });
      if (codeOf(error) === "PROFILE_INCOMPLETE") setNeedsProfile(true);
      else setNotice({ text: messageOf(error), canReload: true });
      return null;
    }
  }, [update]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- only after the server answers
    void load();
  }, [load]);

  /**
   * Send one request and show the answer as it comes. Nothing is ever sent twice from here.
   * Returns the text of a complete answer.
   */
  async function answer(path: string, body: unknown, text: string, typed: boolean) {
    setNotice(null);
    update({ type: "sent", text });
    try {
      let complete = false;
      for await (const event of stream(path, body)) {
        update({ type: "event", event });
        complete = event.name === "done";
        if (complete) break; // What happens to the connection after this does not matter.
      }
      if (!complete) throw new Error("The answer ended too early.");
      return current.current.turns.at(-1)?.text;
    } catch (error) {
      await recover(error, text, typed);
    }
  }

  async function recover(error: unknown, text: string, typed: boolean) {
    const code = codeOf(error);
    if (code === "UNREACHABLE") {
      // The server may have taken it and finished the answer, so look before saying anything.
      const saved = await load();
      if (!saved) {
        if (typed) setDraft(text);
      } else if (!typed) {
        setNotice({ text: "The connection failed. This is where your order stands now." });
      } else if (saved.messages.at(-1)?.text !== text) {
        setDraft(text);
        setNotice({ text: "Your message was not sent, because the connection failed. Send it again." });
      }
      return;
    }
    update({ type: "refused" });
    if (typed) setDraft(text);
    const wait = error instanceof ApiError ? error.details.retry_after_seconds : undefined;
    if (typeof wait === "number") {
      const limit = { text: messageOf(error), retryAt: Date.now() + wait * 1000 };
      setNotice(limit);
      setTimeout(() => setNotice((shown) => (shown === limit ? null : shown)), wait * 1000);
    } else {
      setNotice({ text: messageOf(error) });
    }
    // The chat on this screen is behind the one on the server.
    const isBehind = ["BUSY", "CONFIRMATION_INVALID", "CHOICE_CLOSED"].includes(code ?? "");
    if (isBehind) await load();
    if (code === "PROFILE_INCOMPLETE") setNeedsProfile(true);
  }

  /** onAnswer gets the text of a complete answer. */
  async function sendMessage(message: string, onAnswer?: (text: string) => void) {
    const text = message.trim();
    if (!text || current.current.answering) return;
    setDraft("");
    const reply = await answer("/api/genie/messages", { message: text }, text, true);
    if (reply) onAnswer?.(reply);
  }

  async function confirm(question: Question) {
    const { answering, question: open } = current.current;
    if (answering || !open || !sameQuestion(open, question)) return;
    const body = { confirmation_id: open.confirmation_id, approve: open.approvals };
    await answer("/api/genie/confirm", body, "Confirm", false);
  }

  async function choose(choice: Choice, dishId: string) {
    const { answering, choiceId } = current.current;
    const position = choice.options.findIndex((option) => option.dish_id === dishId);
    if (answering || choice.choice_id !== choiceId || position === -1) return;
    const body = { choice_id: choiceId, dish_id: dishId };
    await answer("/api/genie/choose", body, PICKED[position], false);
  }

  async function clearAllergen(allergen: string) {
    if (current.current.answering) return;
    try {
      const path = `/api/cart/allergens/${encodeURIComponent(allergen)}`;
      update({ type: "allergen_cleared", cart: await send<Cart>("DELETE", path) });
    } catch (error) {
      setNotice({ text: messageOf(error), canReload: true });
    }
  }

  async function reload() {
    setNotice(null);
    await load();
  }

  return {
    chat,
    notice,
    draft,
    setDraft,
    ready,
    needsProfile,
    sendMessage,
    confirm,
    choose,
    clearAllergen,
    reload,
  };
}
