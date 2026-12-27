"""What Genie says in fixed words. The model never writes a preview, a price or an order."""

SORRY = "Sorry, I could not finish that answer. Could you say it in another way?"
NOTHING_ORDERED = "Nothing was ordered. Your cart is saved."
TOO_MANY_CALLS = (
    "That needed more steps than I can take for one message, so I stopped. Nothing was ordered. "
    "Tell me what to do next, one thing at a time."
)
NO_NEW_ORDER = "To be clear: no new order was placed just now. I always show you a preview first."
NOT_SURE = (
    "I am not sure whether your order went through, because our server did not answer. "
    "Say yes again and I will check. It can never be ordered twice."
)


def rupees(amount: int) -> str:
    return f"Rs {amount:,}"


def _minutes(minutes: int) -> str:
    return "1 minute" if minutes == 1 else f"{minutes} minutes"


def _lines(items: list[dict]) -> str:
    return "\n".join(
        f"- {item['quantity']} x {item['name']}: {rupees(item['line_total'])}" for item in items
    )


def preview(shown: dict) -> str:
    place = shown["address"]
    where = ", ".join(place[part] for part in ("address", "area", "city") if place[part])
    limit = f" (your limit is {rupees(shown['max_total'])})" if shown["max_total"] else ""
    return (
        f"Here is your order from {shown['restaurant']['name']}:\n{_lines(shown['items'])}\n"
        f"Total: {rupees(shown['total'])}{limit}\n"
        f"To {where}, in about {_minutes(shown['eta']['eta_minutes'])}.\n\n"
        "Shall I place this order? Say yes, or press Confirm."
    )


def options(choice: dict) -> str:
    lines = [
        f"{number}. {option['name']} from {option['restaurant']['name']}: "
        f"{rupees(option['price'])}, rated {option['rating']}, "
        f"about {_minutes(option['eta_minutes'])}"
        + (f" (recommended: {option['reason'].lower()})" if option["recommended"] else "")
        for number, option in enumerate(choice["options"], start=1)
    ]
    if choice["cart_restaurant"]:
        lines.append(
            f"Your cart has dishes from {choice['cart_restaurant']['name']}. "
            "Choosing another restaurant starts a new cart."
        )
    lines = "\n".join(lines)
    return f"Here are your options:\n{lines}\n\nWhich one would you like?"


# What a tap on an option says in the chat. approval.picked_option understands the same words.
PICKED = ("The first one", "The second one", "The third one")
START_A_NEW_CART = (
    "Your cart already has dishes from another restaurant. Shall I empty it and start a new cart?"
)


def not_added(message: str) -> str:
    return f"I could not add it to your cart. {message}"


def no_preview(message: str) -> str:
    return f"It is in your cart, but I cannot show a preview. {message}"


def approval(total: int, budget: int | None, approvals: list[str]) -> str:
    reasons = {
        "over_budget": f"above your budget of {rupees(budget or 0)}",
        "high_value": "a large order",
    }
    why = " and ".join(reasons[name] for name in approvals)
    return (
        f"Not placed yet. The total is {rupees(total)}, which is {why}. "
        "Do you still want it? Say yes again, or press Confirm."
    )


def placed(order: dict) -> str:
    return (
        f"Order placed! {order['restaurant']['name']} has your order for "
        f"{rupees(order['total'])}. It should arrive in about {_minutes(order['eta_minutes'])}."
    )


def not_placed(message: str) -> str:
    return f"I could not place this order. {message}"
