"""Reads the user's words in code, so that the model never decides what the user agreed to.

A yes must be the whole message. One unknown word, a number or a question mark makes it something
else, and Genie then asks again. Asking once too often is fine. Ordering once too often is not.
"""

import re
import unicodedata

YES = {
    "yes", "yeah", "yep", "sure", "ok", "okay", "confirm", "confirmed", "approve", "approved",
    "proceed", "go ahead", "do it", "place it", "place order", "place the order", "place my order",
    "place this order", "order it", "i confirm", "i approve", "i am sure", "i'm sure",
    "haan", "han", "haanji", "bilkul", "theek hai", "thik hai", "kar do", "kardo", "kar dijiye",
    "karo", "mangwa do", "mangwa dijiye", "bhej do", "bhej dijiye",
    "मंगवा दो", "भेज दो", "हाँ", "हां", "कर दो", "करो", "ठीक है", "बिल्कुल", "👍", "✅",
}  # fmt: skip
# Allowed next to a yes. On their own they mean nothing.
FILLER = {
    "please", "pls", "now", "thanks", "thank you", "and", "it", "order", "the order", "my order",
    "this order", "ji", "bhai", "जी", "ऑर्डर",
}  # fmt: skip
LONGEST = 3  # Words in the longest phrase above.

# What picks one of the options on the screen. -1 is the last one, and None the recommended one.
PICKS = {
    "first": 0, "1st": 0, "1": 0, "pehla": 0, "pehli": 0, "pehle": 0, "पहला": 0, "पहली": 0,
    "second": 1, "2nd": 1, "2": 1, "doosra": 1, "dusra": 1, "doosri": 1, "dusri": 1,
    "दूसरा": 1, "दूसरी": 1,
    "third": 2, "3rd": 2, "3": 2, "teesra": 2, "tisra": 2, "teesri": 2, "तीसरा": 2, "तीसरी": 2,
    "last": -1, "aakhri": -1, "आखिरी": -1,
    "recommended": None, "you": None, "any": None, "anyone": None, "anything": None, "koi": None,
}  # fmt: skip
PICK_FILLER = {
    "the", "one", "option", "number", "please", "pls", "ok", "okay", "yes", "haan", "ji", "bhi",
    "i", "i'll", "i'd", "want", "like", "take", "have", "go", "with", "add", "give", "me", "pick",
    "choose", "decide", "thanks", "wala", "wali", "vala", "vali", "chahiye", "वाला", "वाली",
}  # fmt: skip

NEGATIONS = {
    "no", "not", "never", "don't", "dont", "keep", "nahi", "nahin", "mat", "नहीं", "मत",
}  # fmt: skip
CANCEL = re.compile(r"\bcancel|रद्द|कैंसल|कैंसिल")
# "Can I cancel it?" only wants to know. It must not cancel anything.
CANCEL_QUESTION = re.compile(
    r"\b(?:can|could|may|should|shall|do|does|did|is|was|am|has|will|would)"
    r" (?:i|we|it|this|that|the|my)\b"
    r"|\b(?:did|do|have|are) you\b"
    r"|\b(?:how|what|when|why|whether|if|possible|able|allowed|policy|cancellation)\b"
    r"|\b(?:kya|sakta|sakte|sakti|kaise|kab|kyu|kyun|agar)\b|क्या|सकत|कैसे|कब|क्यों|अगर"
)
# A sentence with a question mark is a request only with one of these: "can you cancel it?".
ASKED_NICELY = re.compile(r"\b(?:please|pls|(?:can|could|will|would) you)\b")
REPLACE = re.compile(
    r"\b(?:replace|switch|new cart|start over)\b|\b(?:empty|clear) (?:it|the cart|my cart)\b"
)
# Genie's own question. "Your cart is empty, shall I add it?" is a different one.
REPLACE_QUESTION = re.compile(
    r"\b(?:new|naya) cart\b|\b(?:empty|clear|replace)\b.*\bcart\b|\bcart khali\b"
)

NUMBER = re.compile(r"(?<!\d)(\d[\d,]{0,11}(?:\.\d{1,3})?)( ?k\b)?(?!\d)")

RUPEES = r"(?:rs\.?|inr|₹|rupees?|rupay[ae]?|रुपये|रुपए|/-)?"
LIMIT_BEFORE = re.compile(
    r"\b(?:under|below|within|less than|up ?to|at most|max|maximum|(?:no|not) more than) ?"
    + RUPEES
    + r" ?$"
)
LIMIT_AFTER = re.compile(
    " ?" + RUPEES + r" ?(?:(?:ke andar|se kam|(?:ke|se) neeche|tak|max|or less)\b|से कम|के अंदर|तक)"
)
# "Under 150 each" and "within 120 minutes" are not limits for an order.
NOT_FOR_THE_ORDER = re.compile(
    " ?" + RUPEES + r" ?(?:%|(?:each|per|apiece|min|hour|hr|km|k?cal|gram|people|person|guest))"
)

CLAIM = re.compile(
    r"\border(?:ed)?\b.{0,20}\b(?:placed|confirmed)\b"
    r"|\b(?:placed|confirmed)\b.{0,15}\border\b"
    r"|\border\b.{0,20}\bon (?:its|the) way\b"
    r"|\bi(?:'ve| have)?(?: just)? ordered\b"
    r"|\border\b.{0,20}\b(?:ho gaya|ho gayi|kar diya|kar di)\b"
)
# In the same sentence, these turn a claim into a plan or a denial.
NO_CLAIM = re.compile(
    r"n't\b|\b(?:not|no|nothing|never|yet|will|would|can|once|after|when|until|before|if|nahi)\b"
)


def _plain(message: str) -> str:
    """Lower case, with one form for each letter and no emoji variations."""
    text = unicodedata.normalize("NFKC", message).casefold().replace("’", "'")
    return re.sub("[\ufe0f\U0001f3fb-\U0001f3ff]", "", text)


def _words(message: str) -> list[str]:
    return [word for word in re.split(r"[\s.,!।]+", _plain(message)) if word]


def is_clear_yes(message: str) -> bool:
    words = _words(message)
    said_yes = False
    while words:
        for size in range(min(LONGEST, len(words)), 0, -1):
            phrase = " ".join(words[:size])
            if phrase in YES or phrase in FILLER:
                said_yes = said_yes or phrase in YES
                words = words[size:]
                break
        else:
            return False  # Something else is in there: a change, a condition, a question.
    return said_yes


def picked_option(message: str, count: int, recommended: int) -> int | None:
    """The position of the option that the user picked, if the message says nothing else.

    A plain yes takes the recommended one. That is safe, because it only leads to a preview.
    """
    words = _words(message)
    if is_clear_yes(message):
        return recommended
    if not all(word in PICKS or word in PICK_FILLER for word in words):
        return None
    picks = {PICKS[word] for word in words if word in PICKS}
    if len(picks) != 1:
        return None  # "First or second", or only "one", which may be a quantity.
    pick = picks.pop()
    if pick is None:
        return recommended
    position = count - 1 if pick == -1 else pick
    return position if position < count else None


def _negated(message: str) -> bool:
    return any(word in NEGATIONS for word in _words(message))


def asks_to_cancel(message: str) -> bool:
    """Whether the user tells Genie to cancel. Every sentence about it must be a request."""
    sentences = re.split(r"(?<=[.!?।\n])", _plain(message))
    about_it = [sentence for sentence in sentences if CANCEL.search(sentence)]
    return bool(about_it) and not _negated(message) and all(map(_is_request, about_it))


def _is_request(sentence: str) -> bool:
    if CANCEL_QUESTION.search(sentence):
        return False
    return "?" not in sentence or bool(ASKED_NICELY.search(sentence))


def asks_to_replace(text: str) -> bool:
    """Whether Genie asks the user to give up the cart."""
    questions = re.findall(r"[^.!?\n]*\?", _plain(text))
    return any(REPLACE_QUESTION.search(question) for question in questions)


def agrees_to_replace(message: str) -> bool:
    """A yes to "Shall I start a new cart?"."""
    asks_for_it = REPLACE.search(_plain(message)) and "?" not in message
    return is_clear_yes(message) or (bool(asks_for_it) and not _negated(message))


def stated_numbers(message: str) -> set[int]:
    """Every number the user wrote in digits. "1,500" and "1.5k" are both 1500."""
    return {_amount(number) for number in NUMBER.finditer(_plain(message))}


def _amount(number: re.Match) -> int:
    digits, thousands = number.groups()
    return round(float(digits.replace(",", "")) * (1000 if thousands else 1))


def stated_limit(message: str) -> int | None:
    """The price limit in words such as "under 300". The last one counts.

    Below 100 it could be minutes, so that is left to the model.
    """
    text, limit = _plain(message), None
    for number in NUMBER.finditer(text):
        before, after = text[: number.start()], text[number.end() :]
        is_limit = LIMIT_BEFORE.search(before) or LIMIT_AFTER.match(after)
        if is_limit and not NOT_FOR_THE_ORDER.match(after) and 100 <= _amount(number) <= 100_000:
            limit = _amount(number)
    return limit


def claims_an_order(text: str) -> bool:
    """Whether the model says that an order was placed. Only code can know that."""
    sentences = re.split(r"[.!?\n]", _plain(text).replace("*", ""))
    return any(CLAIM.search(s) and not NO_CLAIM.search(s) for s in sentences)
