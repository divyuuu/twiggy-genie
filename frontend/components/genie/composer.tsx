import { ArrowUp, Mic, Square, VolumeX } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { Voice } from "@/hooks/use-voice";

type Props = {
  draft: string;
  voice: Voice;
  onSend: (text: string) => void;
  isLocked: boolean;
};

export function Composer({ draft, voice, onSend, isLocked }: Props) {
  const canSend = !isLocked && draft.trim().length > 0;
  return (
    <form
      className="flex items-end gap-1.5 rounded-[1.75rem] border border-input bg-card p-1.5 focus-within:border-primary"
      onSubmit={(event) => {
        event.preventDefault();
        if (canSend) onSend(draft);
      }}
    >
      <textarea
        aria-label="Message to Genie"
        placeholder={voice.state === "listening" ? "Listening…" : "What would you like?"}
        rows={1}
        maxLength={1000}
        enterKeyHint="send"
        value={draft}
        onChange={(event) => voice.typed(event.target.value)}
        onKeyDown={(event) => {
          // While composing, Enter picks a word, for example on a Hindi keyboard.
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            if (canSend) onSend(draft);
          }
        }}
        className="field-sizing-content max-h-40 min-h-11 min-w-0 flex-1 resize-none bg-transparent px-4 py-2.5 text-lg leading-6 outline-none placeholder:text-muted-foreground"
      />
      <VoiceButton voice={voice} draft={draft} isLocked={isLocked} />
      <Button type="submit" size="icon" aria-label="Send" disabled={!canSend}>
        <ArrowUp aria-hidden strokeWidth={2.6} />
      </Button>
    </form>
  );
}

/** Next to Send, never in its place: a tap to stop must not send what was heard. */
function VoiceButton({ voice, draft, isLocked }: { voice: Voice; draft: string; isLocked: boolean }) {
  if (voice.state === "reading") {
    return (
      <Button size="icon" variant="outline" aria-label="Stop reading aloud" onClick={voice.stop}>
        <VolumeX aria-hidden />
      </Button>
    );
  }
  if (!voice.canListen) return null;
  if (voice.state === "listening") {
    return (
      <Button
        size="icon"
        variant="outline"
        aria-label="Stop listening"
        onClick={voice.stop}
        className="border-primary text-primary motion-safe:animate-pulse"
      >
        <Square aria-hidden fill="currentColor" />
      </Button>
    );
  }
  return (
    <Button
      size="icon"
      variant="ghost"
      aria-label="Speak"
      disabled={isLocked}
      onClick={() => voice.listen(draft)}
    >
      <Mic aria-hidden />
    </Button>
  );
}
