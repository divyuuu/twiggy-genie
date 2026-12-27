"""The choice between restaurants, so that Genie does not pick one for the user.

The model only says that the user should choose, and passes on what they said. The cards are built
here, from the search result. That search has already applied diet, allergens, price and ETA.
"""

import uuid
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.errors import AppError, invalid_input
from app.services.schemas import MAX_QUANTITY, Budget

SEARCH = "search_restaurants"
SHOWN = 3


class Wish(BaseModel):
    """Extra inputs of the search. Only Genie's model sees them. They never reach the server."""

    model_config = ConfigDict(extra="forbid", strict=True)

    let_user_choose: Annotated[
        bool,
        Field(
            description="Set to true when the user names no restaurant and does not leave the "
            "choice to you. If several restaurants match, the app then shows up to 3 options, "
            "asks the user which one, and ends your turn. If only one matches, you get the "
            "result as usual: add the best dish without asking."
        ),
    ] = False
    quantity: Annotated[
        int,
        Field(
            ge=1,
            le=MAX_QUANTITY,
            description="Only with let_user_choose: how many of the dish the user wants. "
            "2 for 'noodles for two'. The app remembers it.",
        ),
    ] = 1
    max_total: Annotated[
        Budget | None,
        Field(
            description="Only with let_user_choose: the user's limit for the whole order. "
            "The app remembers it."
        ),
    ] = None


def for_the_model(tool: dict) -> dict:
    """The server's own description of the search, with our inputs added."""
    schema = tool["input_schema"]
    inputs = schema["properties"] | Wish.model_json_schema()["properties"]
    return tool | {"input_schema": schema | {"properties": inputs}}


def split(arguments: dict, remembered_limit: int | None) -> tuple[dict, Wish | None]:
    """Take our own inputs out of the search. Returns no wish if the user does not choose."""
    own = {name: arguments[name] for name in Wish.model_fields if name in arguments}
    search = {name: value for name, value in arguments.items() if name not in own}
    if not own:
        return search, None
    try:
        wish = Wish.model_validate(own)
    except ValidationError as error:
        problems = [(problem["loc"], problem["msg"]) for problem in error.errors()]
        raise invalid_input(problems, "Correct the call and send it again.") from None

    limit = remembered_limit if wish.max_total is None else wish.max_total
    if limit is not None:
        # A dish that cannot fit into the limit is not an option.
        for_one, asked = limit // wish.quantity, search.get("max_price")
        if asked is None or (type(asked) is int and asked > for_one):
            search["max_price"] = for_one
    if not wish.let_user_choose:
        return search, None
    return search | {"limit": SHOWN}, wish


def build(found: dict, query: str, wish: Wish, cart: dict) -> dict | None:
    """The best dish of each restaurant, or None if there is nothing to choose between."""
    places = [place for place in found["restaurants"] if _sells_it(place, query)][:SHOWN]
    if len(places) < 2:
        return None
    dishes = [place["dishes"][0] for place in places]
    best = min(range(len(dishes)), key=lambda i: (-dishes[i]["rating"], dishes[i]["price"]))
    return {
        "choice_id": str(uuid.uuid4()),
        "quantity": wish.quantity,
        "max_total": wish.max_total,
        # Choosing another restaurant than this one starts a new cart. The user is told so.
        "cart_restaurant": cart["restaurant"],
        "options": [
            {
                "dish_id": dish["id"],
                "name": dish["name"],
                "veg_type": dish["veg_type"],
                "price": dish["price"],
                "rating": dish["rating"],
                "eta_minutes": dish["eta_minutes"],
                "restaurant": {"id": place["id"], "name": place["name"]},
                "recommended": index == best,
                "reason": _reason(dishes, best) if index == best else None,
            }
            for index, (place, dish) in enumerate(zip(places, dishes, strict=True))
        ],
    }


def _sells_it(place: dict, query: str) -> bool:
    """ "Dosa Junction" matches the word dosa by its name, and may sell only desserts."""
    by_name = place["matched_on"] == "restaurant"
    return not by_name or query.strip().casefold() in place["cuisine"].casefold()


def _reason(dishes: list[dict], best: int) -> str:
    """Only what the numbers on the cards show."""
    chosen, others = dishes[best], [dish for i, dish in enumerate(dishes) if i != best]
    reasons = []
    if all(chosen["rating"] > other["rating"] for other in others):
        reasons.append("highest rated")
    if all(chosen["price"] < other["price"] for other in others):
        reasons.append("lowest price")
    if all(chosen["eta_minutes"] < other["eta_minutes"] for other in others):
        reasons.append("fastest")
    return " and ".join(reasons).capitalize() or "Among the best rated"


def other_food() -> AppError:
    """Cards cannot say "there is no pizza, but there are noodles". A sentence can."""
    return AppError(
        "NOTHING_FOUND",
        "The search for what the user named found nothing, so other food is not an option yet.",
        "Tell the user that it is not available, and offer the closest dish from no_results as a "
        "yes-or-no question.",
    )


def closed() -> AppError:
    return AppError(
        "CHOICE_CLOSED",
        "These options are not open any more.",
        "Tell me again what you would like.",
    )
