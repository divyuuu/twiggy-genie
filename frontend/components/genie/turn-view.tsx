import * as m from "motion/react-m";
import { ApprovalCard } from "@/components/genie/approval-card";
import { Bill } from "@/components/genie/bill";
import { OptionsCard } from "@/components/genie/options-card";
import { OrderCard } from "@/components/genie/order-card";
import { Steps } from "@/components/genie/steps";
import { Button } from "@/components/ui/button";
import { type Chat, openChoice, openQuestion, parts, type Turn } from "@/lib/chat";
import { rupees } from "@/lib/format";
import type { Choice, Question } from "@/lib/types";

type Props = {
  chat: Chat;
  turn: Turn;
  onConfirm: (question: Question) => void;
  onChoose: (choice: Choice, dishId: string) => void;
  onSend: (text: string) => void;
};

/** One message of the user, and everything Genie did and said about it. */
export function TurnView(props: Props) {
  const { chat, turn } = props;
  const isLast = turn === chat.turns.at(-1);
  const isOpen = isLast && chat.answering;
  return (
    <li className="space-y-5">
      {turn.user && (
        <m.p
          initial={{ opacity: 0, y: 12, scale: 0.97 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          className="ml-auto w-fit max-w-[85%] origin-bottom-right rounded-3xl rounded-br-md bg-secondary px-5 py-3 text-lg leading-snug wrap-anywhere whitespace-pre-wrap"
        >
          <span className="sr-only">You: </span>
          {turn.user}
        </m.p>
      )}
      {parts(turn).map((part, index) =>
        "steps" in part ? (
          <Steps
            key={index}
            steps={part.steps}
            showDishes={isLast && turn.card?.type !== "options"}
          />
        ) : (
          <p key={index} className="text-lg leading-relaxed wrap-anywhere whitespace-pre-wrap">
            {part.text}
          </p>
        ),
      )}
      <CardOf {...props} isLast={isLast} isOpen={isOpen} />
      {isOpen && !turn.card && <Thinking />}
    </li>
  );
}

function CardOf({
  chat,
  turn,
  isLast,
  isOpen,
  onConfirm,
  onChoose,
  onSend,
}: Props & { isLast: boolean; isOpen: boolean }) {
  const { card } = turn;
  const question = openQuestion(chat, turn);
  const confirm = () => question && onConfirm(question);
  const state = question ? "open" : isOpen ? "waiting" : "closed";

  if (card?.type === "options") {
    const choice = openChoice(chat, turn);
    if (!isLast) {
      const places = card.data.options.map((option) => option.restaurant.name);
      return <p className="text-muted-foreground">Options were {places.join(", ")}</p>;
    }
    return (
      <OptionsCard
        choice={card.data}
        state={choice ? "open" : isOpen ? "waiting" : "closed"}
        onChoose={(dishId) => choice && onChoose(choice, dishId)}
      />
    );
  }
  if (card?.type === "preview") {
    if (!isLast) {
      const count = card.data.items.reduce((sum, item) => sum + item.quantity, 0);
      return (
        <p className="text-muted-foreground">
          Earlier preview: {count} {count === 1 ? "dish" : "dishes"} from{" "}
          {card.data.restaurant?.name}, {rupees(card.data.total)}
        </p>
      );
    }
    const refresh = () => onSend("Show me the preview again");
    return <Bill preview={card.data} state={state} onConfirm={confirm} onRefresh={refresh} />;
  }
  if (card?.type === "approval") {
    if (isLast) return <ApprovalCard needed={card.data} state={state} onConfirm={confirm} />;
    return <p className="text-muted-foreground">Asked once more about {rupees(card.data.total)}</p>;
  }
  if (card?.type === "order") {
    const { order_id } = card.data;
    const newest = chat.turns.findLast(
      (other) => other.card?.type === "order" && other.card.data.order_id === order_id,
    );
    // The status in the key shows a new snapshot, for example after "cancel my order".
    return <OrderCard key={card.data.status} snapshot={card.data} isLive={newest === turn} />;
  }
  if (isLast && chat.question && !chat.answering && !card) {
    // The server did not answer while ordering. The same id again can never order twice.
    const open = chat.question;
    return <Button onClick={() => onConfirm(open)}>Check my order again</Button>;
  }
  return null;
}

function Thinking() {
  return (
    <p className="flex gap-1.5 py-2" aria-hidden>
      {[0, 150, 300].map((delay) => (
        <span
          key={delay}
          className="size-2.5 animate-pulse rounded-full bg-primary"
          style={{ animationDelay: `${delay}ms` }}
        />
      ))}
    </p>
  );
}
