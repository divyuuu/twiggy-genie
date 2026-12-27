"""The ten tools. Each only passes its arguments to a service. No safety rule lives here."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from mcp.types import ToolAnnotations
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Profile
from app.services import carts, catalogue, orders
from app.services.past_orders import PastOrders, past_orders
from app.services.schemas import (
    AddToCart,
    CartOut,
    Menu,
    OrderingInput,
    OrderOut,
    PlaceOrder,
    PreviewOrder,
    PreviewOut,
    SearchFilters,
    SearchResult,
    UpdateCartItem,
)

# Hints that clients may use to decide when to ask the user. They protect nothing.
READS = ToolAnnotations(read_only_hint=True)
ADDS = ToolAnnotations(read_only_hint=False, destructive_hint=False)
CHANGES = ToolAnnotations(read_only_hint=False, destructive_hint=True)


class NoInput(OrderingInput):
    pass


class RestaurantId(OrderingInput):
    restaurant_id: str


class OrderId(OrderingInput):
    order_id: str


# The other inputs are the models that REST uses. Over REST, this dish_id is in the URL.
class UpdateCartItemById(UpdateCartItem):
    dish_id: str


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    annotations: ToolAnnotations
    input: type[BaseModel]
    output: type[BaseModel]
    run: Callable[[AsyncSession, Profile, Any], Awaitable[BaseModel]]


WHAT_COUNTS_AS_AN_ALLERGEN = (
    "That includes an allergy, an intolerance or a health condition such as coeliac disease, and "
    "also 'no peanuts' or 'without dairy' with no reason given. It does not include a plain "
    "dislike, such as 'no cheese': just choose another dish. "
)

TOOLS = [
    Tool(
        "search_restaurants",
        "Find dishes this user can order now, grouped by restaurant. Results already fit the "
        "user's diet, allergens and city, and leave out closed restaurants. "
        "query finds only words that are in a dish name, or in a restaurant's name and cuisine. "
        "Leave out all other words, such as dinner, spicy, plate or vegetarian, because they match "
        "nothing. Use the other filters for them. "
        "Pass every allergen the user has mentioned as exclude_allergens. "
        + WHAT_COUNTS_AS_AN_ALLERGEN
        + "They are remembered for "
        "all later calls and no tool can remove them, so never pass one the user did not mention. "
        "max_price is for one dish, not for the whole order. "
        "If nothing matches, no_results says which filter is in the way and lists the closest safe "
        "dishes. Tell the user what each one misses, and never pretend it is what they asked for.",
        ADDS,
        SearchFilters,
        SearchResult,
        carts.search_and_remember,
    ),
    Tool(
        "get_menu",
        "Show every dish of one restaurant. Only dishes with orderable true can be added to the "
        "cart. blocked_reasons says why this user cannot order the others.",
        READS,
        RestaurantId,
        Menu,
        lambda session, profile, data: catalogue.get_menu(session, profile, data.restaurant_id),
    ),
    Tool(
        "add_to_cart",
        "Add a dish to the cart by its dish_id. If the dish is already there, quantity is added to "
        "it. Every time, pass every allergen the user has mentioned as exclude_allergens, even if "
        "you think this dish is safe. "
        + WHAT_COUNTS_AS_AN_ALLERGEN
        + "They are remembered and no tool can remove them. "
        "A cart holds one restaurant. After DIFFERENT_RESTAURANT, ask the user before you repeat "
        "the call with replace_cart true, because that empties the cart first.",
        CHANGES,
        AddToCart,
        CartOut,
        carts.add_to_cart,
    ),
    Tool(
        "update_cart_item",
        "Change a dish that is already in the cart. quantity sets the new quantity, and 0 removes "
        "the dish. replace_with_dish_id swaps it for another dish from the same restaurant and "
        "keeps the quantity unless you send one. If a swap is refused, the original dish stays.",
        CHANGES,
        UpdateCartItemById,
        CartOut,
        lambda session, profile, data: carts.update_cart_item(
            session, profile, data.dish_id, data
        ),
    ),
    Tool(
        "view_cart",
        "Show the cart: dishes, prices, total, delivery time, and what is remembered from chat: "
        "allergens (extra_allergens) and the price limit (max_total).",
        READS,
        NoInput,
        CartOut,
        lambda session, profile, data: carts.view_cart(session, profile),
    ),
    Tool(
        "preview_order",
        "Check the cart and get the confirmation_id that place_order needs. This does not place "
        "the order. Always send max_total when the user states a limit, such as 'under 300'. "
        "The limit then also applies to later previews, until an order is placed. Send a different "
        "one only if the user gives you a new limit. "
        "Then show the user the dishes, total, address and delivery time, and wait for their clear "
        "yes. 'Yes, but make it two' is a change, not a yes: update the cart and preview again.",
        ADDS,
        PreviewOrder,
        PreviewOut,
        orders.preview_order,
    ),
    Tool(
        "place_order",
        "Place the order from the latest preview. Call this only after the user has seen that "
        "preview and given a clear yes. "
        "APPROVAL_REQUIRED means that nothing was ordered yet: tell the user the reason, ask the "
        "user again, and wait for a second clear yes. Only then repeat the call with the approval "
        "that the error names. Never set approve_over_budget or approve_high_value yourself.",
        CHANGES,
        PlaceOrder,
        OrderOut,
        orders.place_order,
    ),
    Tool(
        "track_order",
        "Show the status of an order, with its dishes, total and address.",
        READS,
        OrderId,
        OrderOut,
        lambda session, profile, data: orders.track_order(session, profile, data.order_id),
    ),
    Tool(
        "cancel_order",
        "Cancel an order, if the user asks for it. This works only until the restaurant starts "
        "PREPARING.",
        CHANGES,
        OrderId,
        OrderOut,
        lambda session, profile, data: orders.cancel_order(session, profile, data.order_id),
    ),
    Tool(
        "past_orders",
        "Show this user's last orders, newest first, and their usual: the restaurant and dishes "
        "they ordered most often. Use it only when the user asks for an order from before, such as "
        "'my usual' or 'same as last time'. orderable and blocked_reasons say whether each dish "
        "can be ordered today. To order again, add the dishes with add_to_cart, then use "
        "preview_order and wait for the user's clear yes as always. Prices may have changed since: "
        "the preview has today's prices.",
        READS,
        NoInput,
        PastOrders,
        lambda session, profile, data: past_orders(session, profile),
    ),
]
