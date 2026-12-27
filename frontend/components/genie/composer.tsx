import { ArrowUp } from "lucide-react";
import { Button } from "@/components/ui/button";

type Props = {
  draft: string;
  onDraft: (text: string) => void;
  onSend: (text: string) => void;
  isLocked: boolean;
};

export function Composer({ draft, onDraft, onSend, isLocked }: Props) {
  const canSend = !isLocked && draft.trim().length > 0;
  return (
    <form
      className="flex items-end gap-2 rounded-[1.75rem] border border-input bg-card p-1.5 focus-within:border-primary"
      onSubmit={(event) => {
        event.preventDefault();
        if (canSend) onSend(draft);
      }}
    >
      <textarea
        aria-label="Message to Genie"
        placeholder="What do you feel like eating?"
        rows={1}
        maxLength={1000}
        enterKeyHint="send"
        value={draft}
        onChange={(event) => onDraft(event.target.value)}
        onKeyDown={(event) => {
          // While composing, Enter picks a word, for example on a Hindi keyboard.
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            if (canSend) onSend(draft);
          }
        }}
        className="field-sizing-content max-h-40 min-h-11 flex-1 resize-none bg-transparent px-4 py-2.5 text-lg leading-6 outline-none placeholder:text-muted-foreground"
      />
      <Button type="submit" size="icon" aria-label="Send" disabled={!canSend}>
        <ArrowUp aria-hidden strokeWidth={2.6} />
      </Button>
    </form>
  );
}
