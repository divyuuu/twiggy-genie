"use client";

/**
 * Voice, with the speech features of the browser.
 *
 * What the user says goes into the message box, and only Send sends it. So they always see what was
 * heard: Genie cannot take back a misheard allergy, and a yes must answer the bill on the screen.
 */
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { findListener, forReadingAloud, LANGUAGE, type Listener, problemText } from "@/lib/speech";

const MAX_CHARS = 1000; // As in the message box.
const never = () => () => {};

export type Voice = ReturnType<typeof useVoice>;

export function useVoice(onDraft: (text: string) => void) {
  // The server cannot know what the browser can do, so the button appears after loading.
  const canListen = useSyncExternalStore(never, () => findListener() !== undefined, () => false);
  const [state, setState] = useState<"idle" | "listening" | "reading">("idle");
  const [problem, setProblem] = useState<string | null>(null);
  // Only the current job may change anything. Browsers report the end of a stopped one late.
  const listener = useRef<Listener | null>(null);
  const lastLine = useRef<SpeechSynthesisUtterance | null>(null);
  const hasSpoken = useRef(false);
  const isOpen = useRef(false);

  const stop = useCallback(() => {
    const old = listener.current;
    listener.current = null;
    lastLine.current = null;
    old?.abort();
    window.speechSynthesis?.cancel();
    setState("idle");
  }, []);

  useEffect(() => {
    isOpen.current = true;
    return () => {
      isOpen.current = false;
      stop();
    };
  }, [stop]);

  function listen(draft: string) {
    const Listener = findListener();
    if (!Listener) return;
    stop(); // Or it would hear Genie say "yes".
    setProblem(null);
    const before = draft.trim() ? `${draft.trim()} ` : "";
    const mine = new Listener();
    mine.lang = LANGUAGE;
    mine.interimResults = true;
    mine.onresult = ({ results }) => {
      if (listener.current !== mine) return;
      hasSpoken.current = true;
      const words = Array.from(results, (result) => result[0].transcript).join("");
      onDraft((before + words).slice(0, MAX_CHARS));
    };
    mine.onerror = ({ error }) => {
      if (listener.current === mine) setProblem(problemText(error));
    };
    mine.onend = () => {
      if (listener.current !== mine) return;
      listener.current = null;
      setState("idle");
    };
    listener.current = mine;
    setState("listening");
    mine.start();
  }

  /** The user changed the message box by hand. */
  function typed(text: string) {
    if (listener.current) stop();
    if (text === "") hasSpoken.current = false;
    onDraft(text);
  }

  /** A message goes out. Returns whether it was spoken, so that its answer is read aloud. */
  function sending(): boolean {
    stop();
    setProblem(null);
    const wasSpoken = hasSpoken.current;
    hasSpoken.current = false;
    return wasSpoken;
  }

  function read(text: string) {
    if (!isOpen.current || !window.speechSynthesis) return;
    const lines = forReadingAloud(text).map((line) => {
      const spoken = new SpeechSynthesisUtterance(line.text);
      spoken.lang = line.lang;
      return spoken;
    });
    const last = lines.at(-1);
    if (!last) return;
    stop();
    last.onend = last.onerror = () => {
      if (lastLine.current === last) setState("idle");
    };
    lastLine.current = last;
    setState("reading");
    for (const line of lines) window.speechSynthesis.speak(line);
  }

  return { canListen, state, problem, listen, typed, sending, read, stop };
}
