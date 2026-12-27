"""Talk to Genie over HTTP as the browser does. Never import app code here."""

import json
import random

from tests.fake_model import use
from tests.ordering import ok


class Turn:
    """Everything Genie streamed back for one message."""

    def __init__(self, response):
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/event-stream")
        self.raw = response.text
        self.events = parse(response.text)
        assert self.names[-1] == "done", self.raw

    @property
    def names(self):
        return [name for name, _ in self.events]

    @property
    def text(self):
        return "".join(data["text"] for data in self.all("text"))

    def all(self, name):
        return [data for event, data in self.events if event == name]

    def one(self, name):
        [data] = self.all(name)
        return data

    @property
    def tools(self):
        """The tools that ran or were refused, as (name, error code or None)."""
        return [
            (data["tool"], data["output"]["error"]["code"] if not data["ok"] else None)
            for data in self.all("tool_result")
        ]


def parse(raw):
    events = []
    for block in raw.split("\n\n"):
        lines = [line for line in block.split("\n") if line and not line.startswith(":")]
        if lines:
            assert lines[0].startswith("event: ") and lines[1].startswith("data: "), block
            events.append((lines[0][7:], json.loads(lines[1][6:])))
    return events


def visitor(login, **profile):
    """A new user at a new address, so that no test meets another one's rate limits."""
    address = ".".join(str(random.randint(1, 250)) for _ in range(4))
    return login(**profile) | {"CF-Connecting-IP": address}


def post_message(api, headers, text, **extra):
    return api.post("/api/genie/messages", json={"message": text} | extra, headers=headers)


def send(api, headers, text):
    return Turn(post_message(api, headers, text))


def press_confirm(api, headers, confirmation_id, approve=()):
    body = {"confirmation_id": confirmation_id, "approve": list(approve)}
    return Turn(api.post("/api/genie/confirm", json=body, headers=headers))


def read_chat(api, headers):
    return ok(api.get("/api/genie/chat", headers=headers))


def show_preview(api, headers, model, dish_id="D0001", quantity=1, text="a masala dosa please"):
    """The user asks for a dish, and Genie adds it and shows the preview. Returns that turn."""
    model.plays([use("add_to_cart", dish_id=dish_id, quantity=quantity)], [use("preview_order")])
    turn = send(api, headers, text)
    assert turn.one("preview")["confirmation_id"]
    return turn
