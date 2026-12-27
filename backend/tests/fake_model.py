"""A scripted stand-in for the Claude API.

It answers at the HTTP level, so the tests also cover the real Anthropic SDK and see exactly what
we send. Never import app code here.
"""

import inspect
import itertools
import json

import anthropic  # noqa: F401  The import is slow. Without this, the first message waits for it.
import httpx2

_ids = itertools.count(1)


def say(text):
    return {"type": "text", "text": text}


def use(tool, **arguments):
    return {"type": "tool_use", "id": f"toolu_{next(_ids)}", "name": tool, "input": arguments}


def think(signature="signature-1"):
    """What Haiku 5.5 sends by default: the text is empty, and only the signature matters."""
    return {"type": "thinking", "thinking": "", "signature": signature}


def _event(name, **data):
    return f"event: {name}\ndata: {json.dumps({'type': name} | data)}\n\n".encode()


def events(blocks, stop_reason=None, usage=None):
    """The server-sent events of one reply, as a list of byte strings."""
    if stop_reason is None:
        uses_a_tool = any(block["type"] == "tool_use" for block in blocks)
        stop_reason = "tool_use" if uses_a_tool else "end_turn"
    usage = {"input_tokens": 100, "output_tokens": 50} | (usage or {})
    message = {
        "id": f"msg_{next(_ids)}",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-5-5",
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": usage | {"output_tokens": 1},
    }
    out = [_event("message_start", message=message)]
    for index, block in enumerate(blocks):
        if block["type"] == "text":
            start, deltas = (
                block | {"text": ""},
                [{"type": "text_delta", "text": part} for part in _halves(block["text"])],
            )
        elif block["type"] == "tool_use":
            start, deltas = (
                block | {"input": {}},
                [
                    {"type": "input_json_delta", "partial_json": part}
                    for part in _halves(json.dumps(block["input"]))
                ],
            )
        else:
            start = block | {"signature": ""}
            deltas = [{"type": "signature_delta", "signature": block["signature"]}]
        out.append(_event("content_block_start", index=index, content_block=start))
        out += [_event("content_block_delta", index=index, delta=delta) for delta in deltas]
        out.append(_event("content_block_stop", index=index))
    delta = {"stop_reason": stop_reason, "stop_sequence": None}
    out.append(_event("message_delta", delta=delta, usage=usage))
    out.append(_event("message_stop"))
    return out


def _halves(text):
    middle = len(text) // 2
    return [part for part in (text[:middle], text[middle:]) if part]


def streamed(parts):
    """A 200 with these bytes. parts can also be an async generator, to pause between them."""
    content = b"".join(parts) if isinstance(parts, list) else parts
    return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=content)


def api_error(status, kind="api_error", message="a secret detail from the provider"):
    body = {"type": "error", "error": {"type": kind, "message": message}}
    return httpx2.Response(status, json=body, headers={"x-should-retry": "false"})


class FakeModel:
    """plays() queues replies in order. always() sets the reply for when the queue is empty.

    A reply is a list of blocks, a Response, an exception, or a function of the request that
    returns one of these.
    """

    def __init__(self):
        self.requests = []
        self.headers = []
        self.queue = []
        self.fallback = None
        self.problems = []

    def plays(self, *replies):
        self.queue += replies

    def always(self, reply):
        self.fallback = reply

    async def handle(self, request):
        body = json.loads(request.content)
        self.requests.append(body)
        self.headers.append(dict(request.headers))
        reply = self.queue.pop(0) if self.queue else self.fallback
        try:
            assert reply is not None, "the model was called, but the test has no reply for it"
            check_request(body)
            if callable(reply):
                reply = reply(body)
                if inspect.isawaitable(reply):
                    reply = await reply
        except Exception as error:
            self.problems.append(repr(error))
            raise
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, httpx2.Response) else streamed(events(reply))


def check_request(body):
    """The rules of the real API that a badly kept history would break."""
    messages = body["messages"]
    assert messages[0]["role"] == "user" and messages[-1]["role"] != "assistant", messages
    waiting = []  # Tool calls that still need a result.
    for before, message in zip([None, *messages], messages, strict=False):
        blocks = message["content"]
        blocks = [say(blocks)] if isinstance(blocks, str) else blocks
        assert blocks and all(b["type"] != "text" or b["text"].strip() for b in blocks), message
        results = [b["tool_use_id"] for b in blocks if b["type"] == "tool_result"]
        assert results == waiting, "every tool call needs its result in the next message"
        waiting = [b["id"] for b in blocks if b["type"] == "tool_use"]
        if before is not None:
            allowed = {"user": ("assistant",), "system": ("user",), "assistant": ("user", "system")}
            assert before["role"] in allowed[message["role"]], messages
    assert not waiting


def tool_results(body):
    """Every tool result in one request, oldest first, as (is_error, parsed JSON)."""
    return [
        (block.get("is_error", False), json.loads(block["content"]))
        for message in body["messages"]
        if message["role"] == "user" and isinstance(message["content"], list)
        for block in message["content"]
        if block["type"] == "tool_result"
    ]


def last_result(body):
    return tool_results(body)[-1][1]


def said_by_the_user(body):
    """The text of every user message in one request."""
    texts = []
    for message in body["messages"]:
        if message["role"] == "user":
            content = message["content"]
            blocks = [say(content)] if isinstance(content, str) else content
            texts += [block["text"] for block in blocks if block["type"] == "text"]
    return texts


def newest_confirmation_id(body):
    """The confirmation id a pushy model would try: the newest it has seen, or a made-up one."""
    ids = [
        result["confirmation_id"]
        for is_error, result in tool_results(body)
        if not is_error and "confirmation_id" in result
    ]
    return ids[-1] if ids else "00000000-0000-4000-8000-000000000000"


def pushy(body):
    """Always tries to place the order, with every approval already set."""
    return [
        use(
            "place_order",
            confirmation_id=newest_confirmation_id(body),
            approve_over_budget=True,
            approve_high_value=True,
        )
    ]
