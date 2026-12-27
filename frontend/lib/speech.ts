/** The parts of voice that need no React: types that TypeScript does not have yet, and words. */

/** The browser's speech recognition. Chrome and Safari have it under a name with a prefix. */
export type Listener = {
  lang: string;
  interimResults: boolean;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  abort(): void;
};
type SpeechWindow = {
  SpeechRecognition?: new () => Listener;
  webkitSpeechRecognition?: new () => Listener;
};

/** Undefined in a browser without it, such as Firefox. */
export function findListener() {
  const { SpeechRecognition, webkitSpeechRecognition } = window as SpeechWindow;
  return SpeechRecognition ?? webkitSpeechRecognition;
}

/** Indian English also understands dish names and most Hinglish. */
export const LANGUAGE = "en-IN";
const HINDI_LETTERS = /[\u0900-\u097F]/;

const PROBLEMS: Record<string, string> = {
  "not-allowed": "Allow the microphone for this site in your browser, then try again.",
  "service-not-allowed": "Allow the microphone for this site in your browser, then try again.",
  "audio-capture": "No microphone was found. You can type instead.",
  "no-speech": "I did not hear anything. Try again, or type instead.",
  network: "The voice service cannot be reached. You can type instead.",
};

export const problemText = (code: string) => PROBLEMS[code] ?? "Voice did not work. You can type instead.";

/** Genie's text as separate lines. Chrome can go silent in the middle of a long text. */
export function forReadingAloud(text: string): { text: string; lang: string }[] {
  return text
    .split("\n")
    .map((line) =>
      line
        .replaceAll("*", "")
        .replace(/^\s*- /, "")
        .replace(/\bRs ([\d,]+)/g, (_, amount: string) => `${amount.replaceAll(",", "")} rupees`)
        .replace(/\b(\d+) x /g, "$1 ")
        .trim(),
    )
    .filter((line) => line !== "")
    .map((line) => ({ text: line, lang: HINDI_LETTERS.test(line) ? "hi-IN" : LANGUAGE }));
}
