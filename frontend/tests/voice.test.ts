import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useVoice } from "@/hooks/use-voice";
import { forReadingAloud, problemText } from "@/lib/speech";

/** Stands in for the browser's speech recognition. The tests decide what it hears. */
class FakeListener {
  static last: FakeListener;
  lang = "";
  interimResults = false;
  onresult?: (event: unknown) => void;
  onerror?: (event: unknown) => void;
  onend?: () => void;
  start = vi.fn();
  abort = vi.fn(() => this.onend?.());
  constructor() {
    FakeListener.last = this;
  }
  hears(...parts: string[]) {
    this.onresult?.({ results: parts.map((transcript) => [{ transcript }]) });
  }
}

class FakeUtterance {
  lang = "";
  onend?: () => void;
  onerror?: () => void;
  constructor(public text: string) {}
}

const speaker = { speak: vi.fn(), cancel: vi.fn() };
const readAloud = () => speaker.speak.mock.calls.map(([line]) => line as FakeUtterance);

beforeEach(() => {
  vi.stubGlobal("webkitSpeechRecognition", FakeListener);
  vi.stubGlobal("SpeechSynthesisUtterance", FakeUtterance);
  vi.stubGlobal("speechSynthesis", speaker);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

function open() {
  const onDraft = vi.fn();
  const { result, unmount } = renderHook(() => useVoice(onDraft));
  return { onDraft, unmount, voice: () => result.current, does: (work: () => void) => act(work) };
}

describe("listening", () => {
  it("puts the words in the message box while the user speaks", () => {
    const { onDraft, voice, does } = open();
    expect(voice().canListen).toBe(true);
    does(() => voice().listen(""));
    expect(voice().state).toBe("listening");
    expect(FakeListener.last.lang).toBe("en-IN");
    does(() => FakeListener.last.hears("two masala"));
    does(() => FakeListener.last.hears("two masala dosas", " please"));
    expect(onDraft.mock.calls.map(([text]) => text)).toEqual(["two masala", "two masala dosas please"]);
    does(() => FakeListener.last.onend?.());
    expect(voice().state).toBe("idle");
  });

  it("keeps what was typed before", () => {
    const { onDraft, voice, does } = open();
    does(() => voice().listen("one dosa "));
    does(() => FakeListener.last.hears("no peanuts"));
    expect(onDraft).toHaveBeenLastCalledWith("one dosa no peanuts");
  });

  it("ignores words that arrive after the message was sent", () => {
    const { onDraft, voice, does } = open();
    does(() => voice().listen(""));
    const listener = FakeListener.last;
    does(() => listener.hears("yes"));
    does(() => void voice().sending());
    expect(listener.abort).toHaveBeenCalled();
    onDraft.mockClear();
    does(() => listener.hears("yes please"));
    expect(onDraft).not.toHaveBeenCalled();
    expect(voice().state).toBe("idle");
  });

  it("stops when the user starts to type", () => {
    const { onDraft, voice, does } = open();
    does(() => voice().listen(""));
    const listener = FakeListener.last;
    does(() => voice().typed("x"));
    onDraft.mockClear();
    does(() => listener.hears("noodles"));
    expect(onDraft).not.toHaveBeenCalled();
  });

  it("says what is wrong when the microphone is blocked", () => {
    const { voice, does } = open();
    does(() => voice().listen(""));
    does(() => FakeListener.last.onerror?.({ error: "not-allowed" }));
    does(() => FakeListener.last.onend?.());
    expect(voice().problem).toMatch(/Allow the microphone/);
    expect(voice().state).toBe("idle");
    does(() => voice().listen(""));
    expect(voice().problem).toBeNull();
  });

  it("is not offered by a browser that cannot do it", () => {
    vi.stubGlobal("webkitSpeechRecognition", undefined);
    expect(open().voice().canListen).toBe(false);
  });

  it("stops when the user leaves the page", () => {
    const { voice, does, unmount } = open();
    does(() => voice().listen(""));
    unmount();
    expect(FakeListener.last.abort).toHaveBeenCalled();
  });
});

describe("reading aloud", () => {
  it("is only for a message that was spoken", () => {
    const { voice, does } = open();
    does(() => voice().typed("noodles"));
    expect(voice().sending()).toBe(false);
    does(() => voice().listen(""));
    does(() => FakeListener.last.hears("noodles"));
    let wasSpoken: boolean | undefined;
    does(() => void (wasSpoken = voice().sending()));
    expect(wasSpoken).toBe(true);
    does(() => void (wasSpoken = voice().sending()));
    expect(wasSpoken).toBe(false); // One message, one answer.
  });

  it("forgets the voice when the user deletes the words and types", () => {
    const { voice, does } = open();
    does(() => voice().listen(""));
    does(() => FakeListener.last.hears("noodles"));
    does(() => voice().typed(""));
    does(() => voice().typed("dosa"));
    expect(voice().sending()).toBe(false);
  });

  it("reads each line, and can be stopped", () => {
    const { voice, does } = open();
    does(() => voice().read("Here is your order:\n- 1 x Masala Dosa: Rs 272"));
    expect(readAloud().map((line) => line.text)).toEqual([
      "Here is your order:",
      "1 Masala Dosa: 272 rupees",
    ]);
    expect(voice().state).toBe("reading");
    speaker.cancel.mockClear();
    does(() => voice().stop());
    expect(speaker.cancel).toHaveBeenCalled();
    expect(voice().state).toBe("idle");
  });

  it("is quiet again after the last line", () => {
    const { voice, does } = open();
    does(() => voice().read("One.\nTwo."));
    does(() => readAloud()[1].onend?.());
    expect(voice().state).toBe("idle");
  });

  it("stops before it listens, so that it never hears itself say yes", () => {
    const { voice, does } = open();
    does(() => voice().read("Say yes, or press Confirm."));
    speaker.cancel.mockClear();
    does(() => voice().listen(""));
    expect(speaker.cancel).toHaveBeenCalled();
    expect(voice().state).toBe("listening");
    does(() => readAloud()[0].onend?.()); // The browser reports the stopped line late.
    expect(voice().state).toBe("listening");
  });

  it("does not start after the user left the page", () => {
    const { voice, unmount } = open();
    const { read } = voice();
    unmount();
    read("Order placed!");
    expect(speaker.speak).not.toHaveBeenCalled();
  });
});

describe("words for the voice", () => {
  it.each([
    ["Total: Rs 1,144 (your limit is Rs 1,200)", ["Total: 1144 rupees (your limit is 1200 rupees)"]],
    ["1. **Veg Noodles** from Hub 1: Rs 231\n\nWhich one?", ["1. Veg Noodles from Hub 1: 231 rupees", "Which one?"]],
    ["  \n\n", []],
  ])("%s", (text, lines) => expect(forReadingAloud(text).map((line) => line.text)).toEqual(lines));

  it("uses a Hindi voice for Hindi letters", () => {
    expect(forReadingAloud("Order placed!\nआपका ऑर्डर").map((line) => line.lang)).toEqual(["en-IN", "hi-IN"]);
  });

  it("has a plain sentence for every problem", () => {
    for (const code of ["not-allowed", "service-not-allowed", "no-speech", "audio-capture", "network", "???"])
      expect(problemText(code)).toMatch(/^[A-Z].*\.$/);
  });
});
