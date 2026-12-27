"""The approval gate. It decides what the user's latest message allows.

It knows only what the user wrote and what Genie asked, both from our own database. Nothing that
the model, a tool or the browser says can change its answer.
"""

from dataclasses import dataclass

from app.agent.approval import (
    agrees_to_replace,
    asks_to_cancel,
    is_clear_yes,
    picked_option,
    stated_numbers,
)
from app.agent.options import SEARCH
from app.agent.store import Question
from app.core.errors import AppError


@dataclass(frozen=True)
class Gate:
    text: str
    # What Genie asked at the end of its last turn, if the user saw it.
    question: Question | None
    # The Confirm button was pressed. store.begin has already compared its confirmation id.
    pressed: bool = False

    @property
    def was_asked_to_order(self) -> bool:
        return self.question is not None and self.question.kind in ("order", "approval")

    @property
    def order_is_approved(self) -> bool:
        return self.was_asked_to_order and (self.pressed or is_clear_yes(self.text))

    @property
    def approval_flags(self) -> dict:
        """The approvals to send with the order. Only a second yes gives any."""
        if not self.order_is_approved or self.question.kind != "approval":
            return {}
        return {f"approve_{name}": True for name in self.question.approvals}

    @property
    def choice(self) -> dict | None:
        """The options that the user has just seen."""
        return self.question.choice if self.question else None

    @property
    def chosen(self) -> dict | None:
        """The option that the user tapped, or picked in plain words like "the first one"."""
        if self.choice is None:
            return None
        options = self.choice["options"]
        best = next(i for i, option in enumerate(options) if option["recommended"])
        position = picked_option(self.text, len(options), best)
        return None if position is None else options[position]

    @property
    def cart_may_be_replaced(self) -> bool:
        asked = self.question is not None and self.question.kind == "replace_cart"
        return asked and agrees_to_replace(self.text)

    def check(self, tool: str, arguments: dict, current_limit: int | None) -> dict:
        """Return the arguments that may be sent, or raise. Runs before every call of the model.

        current_limit is the price limit that the server remembers.
        """
        if tool == "place_order":
            raise AppError(
                "NEEDS_USER_YES",
                "Nothing was ordered. You cannot place orders. The app does it after the user's "
                "clear yes to the preview.",
                "If the user wants to order, call preview_order. The app then asks them.",
            )
        if tool == "cancel_order" and (self.was_asked_to_order or not asks_to_cancel(self.text)):
            raise AppError(
                "NEEDS_USER_REQUEST",
                "Nothing was cancelled. The user's latest message does not clearly ask to cancel "
                "an order that was already placed.",
                "If they may want to cancel, say that they can press Cancel order on the order, or "
                'write "cancel it". Do not ask a yes-or-no question: a yes cancels nothing.',
            )
        if tool == "add_to_cart" and arguments.get("replace_cart"):
            # Without this, the server answers DIFFERENT_RESTAURANT and Genie has to ask first.
            return arguments | {"replace_cart": self.cart_may_be_replaced}
        if tool == "preview_order" and self.choice and self.choice["max_total"] is not None:
            # The user stated this limit before they saw the options.
            current_limit = self.choice["max_total"]
            if arguments.get("max_total") is None:
                arguments = arguments | {"max_total": current_limit}
        if tool in ("preview_order", SEARCH) and arguments.get("max_total") is not None:
            self._check_limit(arguments["max_total"], current_limit)
        return arguments

    def _check_limit(self, wanted: object, current: int | None) -> None:
        if type(wanted) is not int:
            raise AppError("INVALID_INPUT", "max_total: must be a whole number", "Send it again.")
        if current is not None and wanted > current and wanted not in stated_numbers(self.text):
            raise AppError(
                "LIMIT_NOT_STATED",
                f"The user's limit is Rs {current}. Their latest message does not contain the "
                f"higher max_total {wanted}.",
                "Leave max_total out to keep the limit, or ask the user for a new number.",
            )
