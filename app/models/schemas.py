"""Shared Pydantic v2 schemas preserving the exact Twiggy Genie MCP contract."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

CITY_CENTERS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.972, 77.595),
    "Mumbai": (19.076, 72.878),
    "Delhi": (28.614, 77.209),
    "Pune": (18.52, 73.857),
    "Chennai": (13.083, 80.271),
    "Hyderabad": (17.385, 78.487),
}


class Profile(BaseModel):
    """User dietary profile, delivery city/location, and budget preferences."""

    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = Field(default_factory=list, max_length=25)
    city: str = Field(..., min_length=1, max_length=50)
    budget: int = Field(500, gt=0, le=100_000)
    address: str = Field("City centre", min_length=1, max_length=200)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in values:
            text = item.strip()
            if not text:
                continue
            if len(text) > 50:
                raise ValueError("Allergen label must be 50 characters or fewer")
            cleaned.append(text)
        return cleaned

    @field_validator("city", "address")
    @classmethod
    def strip_text(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("Value cannot be blank")
        return text


class Match(BaseModel):
    """Restaurant match returned by search_restaurants (excludes untrusted description)."""

    id: str
    name: str
    cuisine: str
    rating: float
    dish_id: str
    dish_name: str = ""
    price: int
    eta: int


class Dish(BaseModel):
    """Eligible dish returned by get_menu."""

    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    rating: float
    prep_minutes: int
    eta: int


class Cart(BaseModel):
    """Public cart model exposed by both MCP tools and REST APIs."""

    items: dict[str, int]
    total: int
    over_budget: bool
    extra_confirmation: bool
    confirmation_id: str | None = None
    expires_at: float | None = None


class OrderLineItem(BaseModel):
    """Immutable dish snapshot captured at order placement time."""

    dish_id: str
    name: str
    unit_price: int
    quantity: int
    line_total: int


class Order(BaseModel):
    """Order record returned by place_order, track_order, cancel_order, and list_orders."""

    order_id: str
    cart: Cart
    status: str
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    delivery_address: str | None = None
    eta: int | None = None
    line_items: list[OrderLineItem] = Field(default_factory=list)


class TokenResponse(BaseModel):
    token: str


class AddToCartRequest(BaseModel):
    dish_id: str = Field(..., min_length=1, max_length=20)
    quantity: int = Field(1, ge=0, le=50)
    replace: bool = False


class ApprovalRequest(BaseModel):
    confirmation_id: str = Field(..., min_length=1, max_length=128)
    approve_budget: bool = False
    confirm_again: bool = False


class ApprovalResponse(BaseModel):
    confirmation_id: str
    approved: bool
    approve_budget: bool
    confirm_again: bool
    expires_at: float


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(..., min_length=1, max_length=128)
    approve_budget: bool = False
    confirm_again: bool = False


class RestaurantDetail(BaseModel):
    """Sanitized restaurant catalog entry for REST browsing."""

    id: str
    name: str
    city: str
    cuisine: str
    description: str
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    injection_flagged: bool = False


class HealthResponse(BaseModel):
    status: str
    restaurants: int
    dishes: int
