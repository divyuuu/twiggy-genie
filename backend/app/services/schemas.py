"""Typed inputs and outputs of the services."""

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.services.eta import Point

# One line of text. Control characters have no use here, and Postgres cannot store NUL.
Line = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
Allergens = Annotated[list[str], Field(max_length=30)]
Budget = Annotated[int, Field(ge=0, le=1_000_000)]
Spice = Annotated[int, Field(ge=0, le=5)]
MAX_QUANTITY = 50


class EvalUserIn(BaseModel):
    diet: str
    allergens: Allergens | None = None
    city: str | None = None
    budget: Budget | None = None


class ProfileIn(BaseModel):
    diet: str
    # Required, so a client that forgets it cannot silently clear someone's allergies.
    allergens: Allergens
    budget: Budget | None = None
    city: Line
    area: Line
    pincode: Annotated[str, Field(pattern=r"^[1-9][0-9]{5}$")]
    address: Line | None = None
    # Only from the browser's "Use my location".
    lat: Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)] | None = None
    lng: Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)] | None = None

    @model_validator(mode="after")
    def both_coordinates_or_none(self) -> Self:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("send both lat and lng, or neither")
        return self

    @property
    def coordinates(self) -> Point | None:
        return None if self.lat is None or self.lng is None else (self.lat, self.lng)


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    diet: str
    allergens: list[str]
    budget: int | None
    city: str
    area: str | None
    pincode: str | None
    address: str | None
    lat: float
    lng: float
    location_source: Literal["browser", "geocoded", "city_centre"]


class SearchFilters(BaseModel):
    # A misspelt filter is an error. Ignoring it would return dishes the user ruled out.
    model_config = ConfigDict(extra="forbid")

    query: Annotated[str, Field(max_length=100)] = ""
    cuisine: str | None = None
    veg_only: bool = False
    max_price: Annotated[int, Field(ge=0)] | None = None
    min_rating: Annotated[float, Field(ge=0, le=5, allow_inf_nan=False)] | None = None
    max_eta_minutes: Annotated[int, Field(ge=1)] | None = None
    min_spice: Spice | None = None
    max_spice: Spice | None = None
    exclude_allergens: Allergens = []
    limit: Annotated[int, Field(ge=1, le=20)] = 5

    @model_validator(mode="after")
    def spice_range_makes_sense(self) -> Self:
        if None not in (self.min_spice, self.max_spice) and self.min_spice > self.max_spice:
            raise ValueError("min_spice is above max_spice")
        return self


class DishOut(BaseModel):
    id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int | None


class MenuDish(DishOut):
    orderable: bool
    blocked_reasons: list[str]


class RestaurantOut(BaseModel):
    """Has no description field on purpose: that text is untrusted. "about" is our own line."""

    id: str
    name: str
    about: str
    cuisine: str
    city: str
    rating: float
    price_band: int
    open_hours: str
    is_open: bool
    distance_km: float | None
    travel_minutes: float | None


class RestaurantMatch(RestaurantOut):
    matched_on: Literal["dish", "restaurant"] | None
    matching_dish_count: int
    dishes: list[DishOut]


class BlockedBy(BaseModel):
    filter: str
    # How many dishes would match if only this filter were removed.
    would_match: int


class Alternative(BaseModel):
    restaurant_id: str
    restaurant_name: str
    dish: DishOut
    # The requested filters this dish does not meet. Never a diet, allergen or city rule.
    misses: list[str]


class NoResults(BaseModel):
    message: str
    blocked_by: list[BlockedBy]
    alternatives: list[Alternative]


class SearchResult(BaseModel):
    city: str
    diet: str
    excluded_allergens: list[str]
    eta_is_approximate: bool
    total_restaurants: int
    restaurants: list[RestaurantMatch]
    no_results: NoResults | None


class Menu(BaseModel):
    restaurant: RestaurantOut
    eta_is_approximate: bool
    dishes: list[MenuDish]


class OrderingInput(BaseModel):
    # A misspelt field is an error. Ignoring it could drop an allergy or a price limit.
    model_config = ConfigDict(extra="forbid")


class AddToCart(OrderingInput):
    dish_id: str
    quantity: Annotated[int, Field(ge=1, le=MAX_QUANTITY)] = 1
    exclude_allergens: Allergens = []
    replace_cart: bool = False


class UpdateCartItem(OrderingInput):
    quantity: Annotated[int, Field(ge=0, le=MAX_QUANTITY)] | None = None
    replace_with_dish_id: str | None = None

    @model_validator(mode="after")
    def asks_for_one_clear_change(self) -> Self:
        if self.quantity is None and self.replace_with_dish_id is None:
            raise ValueError("send quantity, replace_with_dish_id, or both")
        if self.quantity == 0 and self.replace_with_dish_id is not None:
            raise ValueError("a replacement needs a quantity of at least 1")
        return self


class PreviewOrder(OrderingInput):
    max_total: Budget | None = None


class PlaceOrder(OrderingInput):
    confirmation_id: str
    approve_over_budget: bool = False
    approve_high_value: bool = False


class RestaurantRef(BaseModel):
    id: str
    name: str


class OrderItemOut(BaseModel):
    dish_id: str
    name: str
    unit_price: int
    quantity: int
    line_total: int


class CartItemOut(OrderItemOut):
    veg_type: str
    spice_level: int
    allergens: list[str]
    # Not empty when the profile or the restaurant changed after this dish was added.
    blocked_reasons: list[str]


class Eta(BaseModel):
    prep_minutes: int
    distance_km: float
    travel_minutes: float
    eta_minutes: int
    is_approximate: bool


class CartOut(BaseModel):
    restaurant: RestaurantRef | None
    items: list[CartItemOut]
    total: int
    extra_allergens: list[str]
    # The price limit the user stated for this order. Later previews keep to it.
    max_total: int | None
    eta: Eta | None


class AddressOut(BaseModel):
    address: str | None
    area: str | None
    city: str
    pincode: str | None


class PreviewOut(CartOut):
    confirmation_id: str
    expires_at: datetime
    address: AddressOut
    approvals_required: list[Literal["over_budget", "high_value"]]


class OrderOut(BaseModel):
    order_id: str
    status: Literal[
        "PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"
    ]
    can_cancel: bool
    restaurant: RestaurantRef
    items: list[OrderItemOut]
    total: int
    eta_minutes: int
    address: AddressOut
    placed_at: datetime
    cancelled_at: datetime | None
