"""One turn: the user's message, what Genie does about it, and what is saved.

There are three kinds. After a clear yes, or the Confirm button, our own code places the order.
After a tap on an option, or "the first one", it adds that dish and shows the preview. The model is
not asked in either case. For everything else it may use the tools, and gate.py checks every call.
A preview and a choice of options always end the turn, so the user sees them before anything else
can happen.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from typing import TYPE_CHECKING

from mcp import Client

from app.agent import daytime, llm, mcp_client, options, prompt, store, texts
from app.agent.approval import asks_to_replace, claims_an_order
from app.agent.gate import Gate, sets_the_limit
from app.agent.mcp_client import PLACE_ORDER, ToolResult, refusal
from app.agent.store import Opening, Question
from app.agent.stream import EventStream
from app.core.config import settings
from app.core.errors import AppError, describe_crash
from app.models import GenieMessage

if TYPE_CHECKING:  # The SDK is slow to import. See llm.load_sdk.
    from anthropic.types import ContentBlock, Message, ToolUseBlock

logger = logging.getLogger(__name__)

PREVIEW_ONLY = {"confirmation_id", "expires_at", "address", "approvals_required"}
# The preview is not valid any more, but a new one can be.
OUTDATED = {"CART_CHANGED", "CONFIRMATION_EXPIRED", "CONFIRMATION_INVALID"}
NOT_RUN = refusal(AppError("NOT_RUN", "This call did not run.", "Look at the cart first."))


class Turn:
    def __init__(
        self, token: str, user_id: uuid.UUID, text: str, opening: Opening, pressed: bool = False
    ) -> None:
        self.events = EventStream()
        self._token = token
        self._user_id = user_id
        self._text = text
        self._history = opening.history
        self._last_order_id = opening.last_order_id
        self._gate = Gate(text, opening.question, pressed, opening.limit)
        self._mcp: Client
        # What this turn adds to the conversation, in the format of the Claude API.
        self._transcript: list[dict] = [{"role": "user", "content": text}]
        # What the user sees: the text, the latest card, and the question at the end.
        self._reply = ""
        self._card: dict | None = None
        self._question: Question | None = None
        self._calls_of_the_model = 0
        self._calls_shown = 0
        self._cart_is_due = False
        self._claimed_an_order = False
        self._other_restaurant = False
        self._added_a_dish = False
        self._choice: dict | None = None
        self._nothing_found = False  # By a search for a name, such as "pizza".
        self._usage: dict | None = None  # Stays None if the model was not needed.

    async def run(self) -> None:
        """Never raises, and always ends the stream. A lost browser does not stop it."""
        try:
            async with (
                asyncio.timeout(settings.genie_turn_seconds),
                mcp_client.connect(self._token) as self._mcp,
            ):
                if self._gate.order_is_approved:
                    await self._place_order()
                elif option := self._gate.chosen:
                    await self._add_the_choice(option)
                else:
                    await self._chat()
        except Exception as error:  # A timeout too.
            logger.error("a turn failed: %s", describe_crash(error))
            self._stop_after_a_crash()
        try:
            await self._save()
        except Exception as error:
            logger.error("a turn was not saved: %s", describe_crash(error))
            self.events.send("done", {"waiting_for": None, "usage": self._usage})
        self.events.end()

    def _stop_after_a_crash(self) -> None:
        if not self._gate.order_is_approved:
            self._stop(llm.UNAVAILABLE)
        elif not self._shows("order"):
            self._ask_to_check_again()

    async def _save(self) -> None:
        # A yes counts only for a question that reached the browser.
        if not await self.events.all_delivered():
            self._question = None
        message = GenieMessage(
            user_id=self._user_id,
            text=self._text,
            reply=store.storable(self._reply),
            card=store.storable(self._card),
            transcript=store.storable(_without_thinking(self._transcript)),
        )
        await store.finish(self._user_id, message, self._question, self._last_order_id)
        waiting_for = self._question.for_the_browser() if self._question else None
        self.events.send("done", {"waiting_for": waiting_for, "usage": self._usage})

    # After a clear yes. Only this method ever sends place_order.

    async def _place_order(self) -> None:
        question = self._gate.question
        arguments = {"confirmation_id": question.confirmation_id} | self._gate.approval_flags
        result = await self._call(PLACE_ORDER, arguments)
        if result.code == "INTERNAL_ERROR":
            # The order may exist already. An id works only once, so trying again is safe.
            result = await self._call(PLACE_ORDER, arguments)
        if result.code == "CONFIRMATION_USED":
            result = await self._call("track_order", {"order_id": result.details["order_id"]})

        if result.ok:
            self._last_order_id = result.output["order_id"]
            note = prompt.order_placed(self._last_order_id)
            self._transcript.append({"role": "system", "content": note})
            self._say(texts.placed(result.output))
            await self._show_cart()
        elif result.code == "APPROVAL_REQUIRED":
            self._ask_for_approval(question, result.details)
        elif result.code in OUTDATED:
            self._say(result.message)
            preview = await self._call("preview_order", {})
            if preview.ok:
                self._ask_to_order(preview.output)
            else:
                self._say(texts.not_placed(preview.message))
        elif result.code == "INTERNAL_ERROR":
            self._ask_to_check_again()
        else:
            self._say(texts.not_placed(result.message))

    # After the user picked one of the options.

    async def _add_the_choice(self, option: dict) -> None:
        dish_id, quantity = option["dish_id"], self._gate.choice["quantity"]
        note = prompt.option_chosen(dish_id, quantity)
        self._transcript.append({"role": "system", "content": note})
        arguments = {"dish_id": dish_id, "quantity": quantity}
        if await self._may_start_a_new_cart(option):
            arguments["replace_cart"] = True
        added = await self._call("add_to_cart", arguments)
        if added.code == "DIFFERENT_RESTAURANT":
            self._question = Question("replace_cart")
            self._say(texts.START_A_NEW_CART)
        elif not added.ok:
            self._say(texts.not_added(added.message))
        else:
            limit = self._gate.choice["max_total"]
            shown = await self._call("preview_order", {} if limit is None else {"max_total": limit})
            if shown.ok:
                self._ask_to_order(shown.output)
            else:
                self._say(texts.no_preview(shown.message))
        if self._cart_is_due:
            await self._show_cart()

    async def _may_start_a_new_cart(self, option: dict) -> bool:
        """Only if the options said so, and the cart is still from that restaurant."""
        warned = self._gate.choice["cart_restaurant"]
        if warned is None or warned["id"] == option["restaurant"]["id"]:
            return False
        cart = await mcp_client.call(self._mcp, "view_cart", {})
        return cart.ok and cart.output["restaurant"] == warned

    # The three questions that a yes can answer with an order.

    def _ask_to_order(self, preview: dict) -> None:
        self._question = Question("order", preview["confirmation_id"])
        self._show_card("preview", preview)
        self._say(texts.preview(preview))

    def _ask_for_approval(self, question: Question, details: dict) -> None:
        approvals, total, budget = (
            details[key] for key in ("approvals_required", "total", "budget")
        )
        self._question = Question("approval", question.confirmation_id, tuple(approvals))
        # Without this, the model sees a warning in its own name and does not know the reason.
        note = prompt.approval_needed(total, budget)
        self._transcript.append({"role": "system", "content": note})
        self._show_card(
            "approval",
            {
                "confirmation_id": question.confirmation_id,
                "approvals": approvals,
                "total": total,
                "budget": budget,
            },
        )
        self._say(texts.approval(total, budget, approvals))

    def _ask_to_check_again(self) -> None:
        """Nobody knows whether the order exists. The next yes sends the same id again."""
        self._question = self._gate.question
        self.events.send("error", {"code": "ORDER_UNCERTAIN", "message": texts.NOT_SURE})
        self._say(texts.NOT_SURE)

    # Everything else is for the model.

    async def _chat(self) -> None:
        self._transcript.append({"role": "system", "content": "\n".join(self._notes())})
        tools = await mcp_client.tools_for_the_model(self._mcp)
        try:
            async with await llm.new_client() as client:
                answering = True
                while answering:
                    messages = self._history + self._transcript
                    message = await llm.reply(
                        client, prompt.SYSTEM, tools, messages, self._stream_text
                    )
                    self._count(message)
                    answering = await self._handle(message)
        except llm.LlmUnavailable as error:
            self._stop(error)
        if self._cart_is_due:
            await self._show_cart()

    def _count(self, message: Message) -> None:
        """What this turn used so far, for the evals."""
        used, usage = self._usage or {}, message.usage
        cached = (usage.cache_creation_input_tokens or 0) + (usage.cache_read_input_tokens or 0)
        cost = llm.price_of(usage) / 1_000_000
        self._usage = {
            "input_tokens": used.get("input_tokens", 0) + usage.input_tokens + cached,
            "output_tokens": used.get("output_tokens", 0) + usage.output_tokens,
            "cost_usd": round(used.get("cost_usd", 0) + cost, 6),
        }

    def _notes(self) -> list[str]:
        """What the model has to know and cannot see. Never any text from a tool result."""
        part = daytime.part_of_day()
        notes = [prompt.time_of_day(part.name, part.cuisines)]
        if self._last_order_id:
            notes.append(prompt.latest_order(self._last_order_id))
        if self._gate.was_asked_to_order:
            notes.append(prompt.PREVIEW_NOT_APPROVED)
        if self._gate.cart_may_be_replaced:
            notes.append(prompt.MAY_REPLACE_CART)
        if self._gate.choice:
            notes.append(prompt.options_shown(self._gate.choice))
        return notes

    async def _handle(self, message: Message) -> bool:
        """Act on one reply of the model. Returns whether the model goes on."""
        text = "".join(block.text for block in message.content if block.type == "text")
        calls = [block for block in message.content if block.type == "tool_use"]
        finished = message.stop_reason in ("end_turn", "tool_use")
        if not finished or not (calls or text.strip()):
            # A cut-off call could have lost an allergen or a limit, so none of them runs.
            self._say(texts.SORRY)
            return False
        self._transcript.append({"role": "assistant", "content": _as_input(message.content)})
        self._claimed_an_order = self._claimed_an_order or claims_an_order(text)
        if calls:
            return await self._run_calls(calls)
        self._correct_a_false_claim()
        if (self._other_restaurant and "?" in text) or asks_to_replace(text):
            self._question = Question("replace_cart")
        return False

    async def _run_calls(self, calls: list[ToolUseBlock]) -> bool:
        results, preview = [], None
        limit = settings.genie_max_tool_calls
        try:
            for call in calls:
                if preview or self._choice or self._calls_of_the_model == limit:
                    break
                self._calls_of_the_model += 1
                result = await self._call_if_allowed(call.name, call.input)
                results.append(_result_block(call, result))
                if call.name == "preview_order" and result.ok:
                    preview = result.output
        finally:
            # The API needs a result for every call, also for those that did not run.
            results += [_result_block(call, NOT_RUN) for call in calls[len(results) :]]
            self._transcript.append({"role": "user", "content": results})
        if preview:
            self._correct_a_false_claim()
            self._ask_to_order(preview)
            return False
        if self._choice:
            self._correct_a_false_claim()
            self._question = Question("choice", choice=self._choice)
            self._show_card("options", self._choice)
            self._say(texts.options(self._choice))
            return False
        if self._calls_of_the_model == limit:
            self._say(texts.TOO_MANY_CALLS)
            return False
        return True

    async def _call_if_allowed(self, tool: str, arguments: dict) -> ToolResult:
        cart = {"items": [], "max_total": None}
        wish = None
        if sets_the_limit(tool, arguments):
            seen = await mcp_client.call(self._mcp, "view_cart", {})
            if not seen.ok:
                return await self._call(tool, arguments, refused=seen)
            cart = seen.output
        try:
            arguments = self._gate.check(tool, arguments, cart)
            if tool == options.SEARCH:
                arguments, wish = options.split(arguments, cart["max_total"])
                if wish and self._nothing_found and not arguments.get("query"):
                    raise options.other_food()
        except AppError as error:
            return await self._call(tool, arguments, refused=refusal(error))
        result = await self._call(tool, arguments)
        if tool == options.SEARCH and result.ok and arguments.get("query"):
            self._nothing_found = not result.output["restaurants"]
        if wish and result.ok and not self._added_a_dish:
            query = arguments.get("query", "")
            self._choice = options.build(result.output, query, wish, cart)
        return result

    def _correct_a_false_claim(self) -> None:
        if self._claimed_an_order and not self._shows("order"):
            self._say(texts.NO_NEW_ORDER)

    def _stop(self, error: llm.LlmUnavailable) -> None:
        self._question = None  # This message is now the last thing the user sees.
        self.events.send("error", {"code": error.code, "message": error.message})
        self._say(f"{error.message} {texts.NOTHING_ORDERED}")

    # What the user sees.

    async def _call(
        self, tool: str, arguments: dict, refused: ToolResult | None = None
    ) -> ToolResult:
        """Run one tool and show it. A call that the gate refused is shown and not sent."""
        self._calls_shown += 1
        step = {"id": self._calls_shown, "tool": tool}
        self.events.send("tool_start", step | {"input": arguments})
        result = refused or await mcp_client.call(self._mcp, tool, arguments)
        self.events.send("tool_result", step | {"ok": result.ok, "output": result.output})

        if arguments.get("exclude_allergens") or arguments.get("max_total"):
            self._cart_is_due = True  # The cart shows both, and they are saved even on an error.
        if tool == "add_to_cart":
            self._other_restaurant = result.code == "DIFFERENT_RESTAURANT"
            self._added_a_dish = self._added_a_dish or result.ok
        if result.ok and tool in ("add_to_cart", "update_cart_item", "view_cart"):
            self._send_cart(result.output)
        elif result.ok and tool == "preview_order":
            self._send_cart({k: v for k, v in result.output.items() if k not in PREVIEW_ONLY})
        elif result.ok and tool in (PLACE_ORDER, "track_order", "cancel_order"):
            self._show_card("order", result.output)
        return result

    async def _show_cart(self) -> None:
        cart = await mcp_client.call(self._mcp, "view_cart", {})
        if cart.ok:
            self._send_cart(cart.output)

    def _send_cart(self, cart: dict) -> None:
        self._cart_is_due = False
        self.events.send("cart", cart)

    def _show_card(self, kind: str, data: dict) -> None:
        """A card is saved with the message, so the browser can show it again."""
        self._card = {"type": kind, "data": data}
        self.events.send(kind, data)

    def _shows(self, kind: str) -> bool:
        return self._card is not None and self._card["type"] == kind

    def _stream_text(self, text: str, new_paragraph: bool = False) -> None:
        if new_paragraph and self._reply:
            text = f"\n\n{text}"
        self._reply += text
        self.events.send("text", {"text": text})

    def _say(self, text: str) -> None:
        """Our own words, not the model's. The model sees them later as part of its reply."""
        self._stream_text(text, new_paragraph=True)
        block = {"type": "text", "text": text}
        if self._transcript[-1]["role"] == "assistant":
            self._transcript[-1]["content"].append(block)
        else:
            self._transcript.append({"role": "assistant", "content": [block]})


def _as_input(blocks: list[ContentBlock]) -> list[dict]:
    """The reply in the form that the API takes back. Thinking must go back unchanged."""
    fields = {
        "text": ("text",),
        "tool_use": ("id", "name", "input"),
        "thinking": ("thinking", "signature"),
        "redacted_thinking": ("data",),
    }
    return [
        {"type": block.type} | {name: getattr(block, name) for name in fields[block.type]}
        for block in blocks
        if block.type != "text" or block.text.strip()
    ]


def _without_thinking(transcript: list[dict]) -> list[dict]:
    """Thinking is valid only while the messages before it stay the same.

    Later turns leave out the oldest messages, so a finished turn is saved without it.
    """
    return [
        entry | {"content": [b for b in entry["content"] if "thinking" not in b["type"]]}
        if entry["role"] == "assistant"
        else entry
        for entry in transcript
    ]


def _result_block(call: ToolUseBlock, result: ToolResult) -> dict:
    return {
        "type": "tool_result",
        "tool_use_id": call.id,
        "content": json.dumps(result.output, ensure_ascii=False),
        "is_error": not result.ok,
    }
