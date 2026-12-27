/**
 * The chat as the screen shows it. Pure functions, so every rule here is easy to test.
 *
 * Nothing here decides whether an order is safe or allowed. The server does. This only keeps the
 * Confirm button in step with the question that the server says is open.
 */
import type {
  Card,
  Cart,
  Choice,
  GenieEvent,
  Question,
  SavedChat,
  ToolOutput,
  Waiting,
} from "@/lib/types";

export type Step = {
  id: number;
  tool: string;
  input: ToolOutput;
  /** How much text Genie had written when this step began. */
  at: number;
  /** Missing while the tool is still running. */
  ok?: boolean;
  output?: ToolOutput;
};

/** One message of the user, and Genie's answer. */
export type Turn = { id: number; user: string; steps: Step[]; text: string; card: Card | null };

export type Chat = {
  turns: Turn[];
  cart: Cart | null;
  /** The question that a yes answers now. */
  question: Question | null;
  /** The options that a tap answers now. */
  choiceId: string | null;
  /** Both before the message that is on its way, in case the server refuses it. */
  before: Open;
  answering: boolean;
};

type Open = Pick<Chat, "question" | "choiceId">;
const NOTHING_OPEN = { question: null, choiceId: null };

export type Action =
  | { type: "loaded"; chat: SavedChat; cart: Cart }
  | { type: "sent"; text: string }
  | { type: "event"; event: GenieEvent }
  /** The server did not take the message, so nothing changed there. */
  | { type: "refused" }
  /** We do not know what happened, and cannot ask. */
  | { type: "lost" }
  | { type: "allergen_cleared"; cart: Cart };

export const EMPTY: Chat = {
  turns: [],
  cart: null,
  ...NOTHING_OPEN,
  before: NOTHING_OPEN,
  answering: false,
};

export function reduce(chat: Chat, action: Action): Chat {
  switch (action.type) {
    case "loaded": {
      const { messages, busy, waiting_for } = action.chat;
      const turns = messages.map((message, index) => ({
        ...newTurn(index, message.text),
        text: message.reply,
        card: message.card,
      }));
      if (busy) {
        // The server saves a turn when it is complete. Until then, keep what we have of it.
        const ours = chat.answering ? chat.turns.at(-1) : undefined;
        turns.push({ ...(ours ?? newTurn(0, "")), id: turns.length });
      }
      return { ...EMPTY, ...open(waiting_for), turns, cart: action.cart, answering: busy };
    }
    case "sent": {
      const turn = newTurn((chat.turns.at(-1)?.id ?? -1) + 1, action.text);
      return {
        ...chat,
        turns: [...chat.turns, turn],
        ...NOTHING_OPEN, // One yes answers one question.
        before: { question: chat.question, choiceId: chat.choiceId },
        answering: true,
      };
    }
    case "event":
      return applyEvent(chat, action.event);
    case "refused":
      return {
        ...chat,
        turns: chat.turns.slice(0, -1),
        ...chat.before,
        answering: false,
      };
    case "lost":
      return { ...chat, ...NOTHING_OPEN, answering: false };
    case "allergen_cleared":
      // The cart changed, so the preview on the screen is not valid any more.
      return { ...chat, cart: action.cart, question: null };
  }
}

function applyEvent(chat: Chat, event: GenieEvent): Chat {
  switch (event.name) {
    case "text":
      return changeLast(chat, (turn) => ({ text: turn.text + event.data.text }));
    case "tool_start":
      return changeLast(chat, (turn) => ({
        steps: [...turn.steps, { ...event.data, at: turn.text.length }],
      }));
    case "tool_result": {
      const { id, ok, output } = event.data;
      return changeLast(chat, (turn) => ({
        steps: turn.steps.map((step) => (step.id === id ? { ...step, ok, output } : step)),
      }));
    }
    case "cart":
      return { ...chat, cart: event.data };
    case "options":
    case "preview":
    case "approval":
    case "order":
      return changeLast(chat, () => ({ card: { type: event.name, data: event.data } as Card }));
    case "done":
      return { ...chat, ...open(event.data.waiting_for), answering: false };
    case "error":
      return chat; // The same words also arrive as text.
  }
}

function changeLast(chat: Chat, change: (turn: Turn) => Partial<Turn>): Chat {
  const last = chat.turns.at(-1);
  if (!last) return chat;
  return { ...chat, turns: [...chat.turns.slice(0, -1), { ...last, ...change(last) }] };
}

const newTurn = (id: number, user: string): Turn => ({ id, user, steps: [], text: "", card: null });

function open(waiting: Waiting): Open {
  if (waiting?.kind === "choice") return { question: null, choiceId: waiting.choice_id };
  return { question: waiting, choiceId: null };
}

export function sameQuestion(a: Question | null, b: Question | null): boolean {
  return a?.kind === b?.kind && a?.confirmation_id === b?.confirmation_id;
}

/** What the button of this turn's card sends, or null when that card is not the open question. */
export function openQuestion(chat: Chat, turn: Turn): Question | null {
  const { question, answering } = chat;
  if (!question || answering || !turn.card || turn !== chat.turns.at(-1)) return null;
  const { type, data } = turn.card;
  if (type === "order" || type === "options") return null;
  const kind = { preview: "order", approval: "approval" }[type];
  if (kind !== question.kind) return null;
  return data.confirmation_id === question.confirmation_id ? question : null;
}

/** The options of this turn's card if the user can choose now, or null. */
export function openChoice(chat: Chat, turn: Turn): Choice | null {
  if (chat.answering || turn.card?.type !== "options" || turn !== chat.turns.at(-1)) return null;
  return turn.card.data.choice_id === chat.choiceId ? turn.card.data : null;
}

/** What a tap says in the chat. The same words as in backend/app/agent/texts.py. */
export const PICKED = ["The first one", "The second one", "The third one"];

// How the app's own summary starts. See backend/app/agent/texts.py.
const SUMMARY = {
  options: "Here are your options:",
  preview: "Here is your order from ",
  approval: "Not placed yet. The total is ",
  order: null,
};

/** Genie's words, without the summary that the card already shows. */
export function visibleText(turn: Turn): string {
  const start = turn.card && SUMMARY[turn.card.type];
  const index = start ? turn.text.lastIndexOf(start) : -1;
  return (index === -1 ? turn.text : turn.text.slice(0, index)).trimEnd();
}

export type Part = { text: string } | { steps: Step[] };

/** Text and steps in the order in which they arrived. */
export function parts(turn: Turn): Part[] {
  const text = visibleText(turn);
  const list: Part[] = [];
  let shown = 0;
  const addText = (end: number) => {
    const piece = text.slice(shown, end).trim();
    if (piece) list.push({ text: piece });
    shown = end;
  };
  for (const step of turn.steps) {
    addText(step.at);
    const last = list.at(-1);
    if (last && "steps" in last) last.steps.push(step);
    else list.push({ steps: [step] });
  }
  addText(text.length);
  return list;
}
