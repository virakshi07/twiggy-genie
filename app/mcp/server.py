"""MCP server factory delegating all 8 competition tools to CommerceService."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from app.core.config import Settings
from app.core.context import get_current_uid
from app.core.exceptions import TwiggyError
from app.models.schemas import Cart, Dish, Match, Order
from app.services.commerce_service import CommerceService


def create_mcp_server(commerce: CommerceService, settings: Settings) -> FastMCP:
    """Create the FastMCP instance with DNS rebinding protection and exactly 8 tools."""
    server = FastMCP(
        "Twiggy",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=settings.enable_dns_rebinding_protection,
            allowed_hosts=list(settings.allowed_hosts),
            allowed_origins=list(settings.allowed_origins),
        ),
    )

    def _run(fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except TwiggyError as exc:
            raise ValueError(str(exc)) from exc

    @server.tool()
    def search_restaurants(
        cuisine: str = "",
        veg: bool = False,
        max_price: int | None = None,
        min_rating: float = 0,
        max_eta: int = 180,
        min_spice: int = 0,
        query: str = "",
    ) -> list[Match]:
        """Find open local restaurants with their cheapest matching eligible dish. ETA in minutes."""
        return _run(
            commerce.search_restaurants,
            get_current_uid(),
            cuisine=cuisine,
            veg=veg,
            max_price=max_price,
            min_rating=min_rating,
            max_eta=max_eta,
            min_spice=min_spice,
            query=query,
        )

    @server.tool()
    def get_menu(restaurant_id: str) -> list[Dish]:
        """Return diet and allergy compatible dishes for an open local restaurant."""
        return _run(commerce.get_menu, get_current_uid(), restaurant_id)

    @server.tool()
    def add_to_cart(dish_id: str, quantity: int = 1, replace: bool = False) -> Cart:
        """Increment quantity, or set absolute quantity with replace=true. Zero removes. Any edit invalidates preview."""
        return _run(
            commerce.add_to_cart,
            get_current_uid(),
            dish_id,
            quantity=quantity,
            replace=replace,
        )

    @server.tool()
    def view_cart() -> Cart:
        """View current user cart."""
        return _run(commerce.view_cart, get_current_uid())

    @server.tool()
    def preview_order() -> Cart:
        """Show total and issue a single-use five-minute confirmation. Wait for explicit approval."""
        return _run(commerce.preview_order, get_current_uid())

    @server.tool()
    def place_order(
        confirmation_id: str,
        approve_budget: bool = False,
        confirm_again: bool = False,
    ) -> Order:
        """Only after approval. Ask again above INR 2000 and request explicit budget override if needed."""
        return _run(
            commerce.place_order,
            get_current_uid(),
            confirmation_id,
            approve_budget=approve_budget,
            confirm_again=confirm_again,
        )

    @server.tool()
    def track_order(order_id: str) -> Order:
        """Read simulated order status."""
        return _run(commerce.track_order, get_current_uid(), order_id)

    @server.tool()
    def cancel_order(order_id: str) -> Order:
        """Cancel before preparation."""
        return _run(commerce.cancel_order, get_current_uid(), order_id)

    return server
