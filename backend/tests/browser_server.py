"""The real server with a scripted model, for trying the frontend without the Claude API.

Set TEST_DATABASE_URL to a local database, then run: python -m tests.browser_server
Everything except the model is real: the rules, the approval gate, the cart and the orders.
"""

import asyncio
import os

from tests.conftest import run_module  # Refuses a database that is not local.
from tests.fake_model import FakeModel, last_result, say, tool_results, use

os.environ["ALLOWED_ORIGINS"] = "http://localhost:3000"
os.environ["GENIE_IP_MESSAGES_PER_MINUTE"] = os.environ["GENIE_IP_MESSAGES_PER_DAY"] = "100000"
os.environ["NOMINATIM_URL"] = ""  # No real address lookups.

STEP_SECONDS = 0.35  # Long enough to see each step appear.


def found(body, index=0):
    """The id of a dish in the latest search result."""
    return last_result(body)["restaurants"][0]["dishes"][index]["id"]


def in_cart(body):
    """The id of the dish that the latest cart or preview shows."""
    carts = [result for error, result in tool_results(body) if not error and result.get("items")]
    return carts[-1]["items"][0]["dish_id"]


def order(query, quantity):
    return [
        lambda body: [say("Let me look."), use("search_restaurants", query=query)],
        lambda body: [use("add_to_cart", dish_id=found(body), quantity=quantity)],
        lambda body: [use("preview_order")],
    ]


# What the user writes, and the replies of the model to it, one for each step.
SCRIPT = {
    "one masala dosa, please": order("masala dosa", 1),
    "two masala dosas": order("masala dosa", 2),
    "twelve idli sambar": order("idli sambar", 12),
    "yes, but make it three": [
        lambda body: [use("update_cart_item", dish_id=in_cart(body), quantity=3)],
        lambda body: [use("preview_order")],
    ],
    "i can't have dairy": [
        lambda body: [use("search_restaurants", query="dosa", exclude_allergens=["dairy"])],
        lambda body: [say("Noted, no dairy from now on. Would you like one of these dosas?")],
    ],
    "add lemon rice": [
        lambda body: [use("add_to_cart", dish_id="D0010")],
        lambda body: [say("That one has peanuts, and your profile says to avoid them.")],
    ],
    "noodles for two": [
        lambda body: [use("search_restaurants", query="noodles", let_user_choose=True, quantity=2)],
    ],
    "show me the preview again": [lambda body: [use("preview_order")]],
    "write some html": [
        lambda body: [say('<img src=x onerror="alert(1)"> [link](https://evil.example) **bold**')]
    ],
}


def last_message(body):
    """The user's newest message, and how many replies the model gave to it already."""
    replies = 0
    for message in reversed(body["messages"]):
        if message["role"] == "user" and isinstance(message["content"], str):
            return message["content"], replies
        replies += message["role"] == "assistant"
    raise AssertionError("no user message")


async def play(body):
    text, replies = last_message(body)
    await asyncio.sleep(STEP_SECONDS)
    steps = SCRIPT.get(text.lower(), [lambda body: [say("What would you like to eat?")]])
    return steps[replies](body)


def main():
    import httpx2
    import uvicorn

    run_module("alembic", "upgrade", "head")
    run_module("app.seed")

    from app.agent import llm
    from app.main import app

    model = FakeModel()
    model.always(play)
    llm.transport = httpx2.MockTransport(model.handle)
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")


if __name__ == "__main__":
    main()
