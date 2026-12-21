"""Shared commerce service layer backing both REST routes and MCP tools."""

from __future__ import annotations

import json
import secrets
import time
from typing import Any

from app.core.config import Settings
from app.core.database import DatabaseManager
from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
    ValidationError,
)
from app.core.security import constant_time_equals, generate_token
from app.models.schemas import (
    ApprovalResponse,
    Cart,
    Dish,
    Match,
    Order,
    OrderLineItem,
    Profile,
    RestaurantDetail,
)
from app.services.catalog import Catalog
from app.services.guardrails import (
    calculate_travel_minutes,
    is_dish_safe,
    is_restaurant_available,
    sanitize_description,
)

ORDER_STATUSES = [
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
]


def _default_cart_record() -> dict[str, Any]:
    return {
        "items": {},
        "total": 0,
        "over_budget": False,
        "extra_confirmation": False,
        "confirmation_id": None,
        "expires_at": None,
        "server_approved": False,
        "server_budget_approved": False,
        "server_extra_confirmed": False,
    }


def _to_public_cart(record: dict[str, Any]) -> Cart:
    return Cart(
        items=dict(record.get("items", {})),
        total=int(record.get("total", 0)),
        over_budget=bool(record.get("over_budget", False)),
        extra_confirmation=bool(record.get("extra_confirmation", False)),
        confirmation_id=record.get("confirmation_id"),
        expires_at=record.get("expires_at"),
    )


class CommerceService:
    """Transport-agnostic ordering, cart, preview, approval, and order lifecycle service."""

    def __init__(
        self,
        db: DatabaseManager,
        catalog: Catalog,
        settings: Settings,
    ) -> None:
        self.db = db
        self.catalog = catalog
        self.settings = settings

    def _load_state(self, conn, uid: str) -> tuple[Profile, dict[str, Any]]:
        row = conn.execute(
            "SELECT profile, cart FROM users WHERE uid=?", (uid,)
        ).fetchone()
        if not row:
            raise UnauthorizedError("Invalid bearer token")
        profile = Profile.model_validate_json(row[0])
        raw_cart = json.loads(row[1])
        record = _default_cart_record()
        record.update(raw_cart)
        return profile, record

    def _save_cart_record(self, conn, uid: str, record: dict[str, Any]) -> None:
        conn.execute(
            "UPDATE users SET cart=? WHERE uid=?",
            (json.dumps(record), uid),
        )

    def _validate_items(
        self,
        profile: Profile,
        items: dict[str, int],
        *,
        preserve_preview_from: dict[str, Any] | None = None,
    ) -> tuple[Cart, dict[str, Any]]:
        if not isinstance(items, dict):
            raise ValidationError("Invalid cart items")

        clean_items: dict[str, int] = {}
        restaurant_ids: set[str] = set()
        total_quantity = 0
        total_price = 0

        for dish_id, qty in items.items():
            if not isinstance(qty, int) or qty < 1:
                raise ValidationError("Invalid dish or quantity")
            if qty > self.settings.max_item_quantity:
                raise ValidationError(
                    f"Maximum {self.settings.max_item_quantity} units per dish"
                )
            dish = self.catalog.dishes.get(dish_id)
            if dish is None:
                raise ValidationError("Invalid dish or quantity")
            restaurant = self.catalog.restaurants[dish["restaurant_id"]]
            if not is_dish_safe(profile, dish) or not is_restaurant_available(
                profile,
                restaurant,
                enforce_open_hours=self.settings.enforce_open_hours,
            ):
                raise ValidationError("Dish unavailable or conflicts with profile")
            restaurant_ids.add(dish["restaurant_id"])
            total_quantity += qty
            total_price += dish["price"] * qty
            clean_items[dish_id] = qty

        if len(restaurant_ids) > 1:
            raise ValidationError("Choose one restaurant")
        if total_quantity > self.settings.max_cart_items:
            raise ValidationError(
                f"Maximum {self.settings.max_cart_items} total items per order"
            )

        record = _default_cart_record()
        record["items"] = clean_items
        record["total"] = total_price
        record["over_budget"] = total_price > profile.budget
        record["extra_confirmation"] = (
            total_price > self.settings.extra_confirmation_threshold
        )

        # Preserve active unexpired preview only when cart total and contents still match.
        if (
            preserve_preview_from
            and clean_items
            and preserve_preview_from.get("confirmation_id")
            and preserve_preview_from.get("expires_at")
            and time.time() < float(preserve_preview_from["expires_at"])
            and int(preserve_preview_from.get("total", -1)) == total_price
        ):
            record["confirmation_id"] = preserve_preview_from["confirmation_id"]
            record["expires_at"] = preserve_preview_from["expires_at"]
            record["server_approved"] = bool(
                preserve_preview_from.get("server_approved", False)
            )
            record["server_budget_approved"] = bool(
                preserve_preview_from.get("server_budget_approved", False)
            )
            record["server_extra_confirmed"] = bool(
                preserve_preview_from.get("server_extra_confirmed", False)
            )

        return _to_public_cart(record), record

    def search_restaurants(
        self,
        uid: str,
        *,
        cuisine: str = "",
        veg: bool = False,
        max_price: int | None = None,
        min_rating: float = 0,
        max_eta: int = 180,
        min_spice: int = 0,
        query: str = "",
    ) -> list[Match]:
        """Find open local restaurants with their cheapest matching eligible dish."""
        if min_spice < 0 or min_spice > 5:
            raise ValidationError("min_spice must be between 0 and 5")
        if min_rating < 0 or min_rating > 5:
            raise ValidationError("min_rating must be between 0 and 5")
        if max_eta < 0:
            raise ValidationError("max_eta must be non-negative")
        if max_price is not None and max_price < 0:
            raise ValidationError("max_price must be non-negative")

        with self.db.read_connection() as conn:
            profile, _ = self._load_state(conn, uid)

        cuisine_filter = cuisine.strip().lower()
        query_tokens = [tok for tok in query.strip().lower().split() if tok]
        price_cap = max_price if max_price is not None else profile.budget

        results: list[Match] = []
        for rid, restaurant in self.catalog.restaurants.items():
            if not is_restaurant_available(
                profile,
                restaurant,
                enforce_open_hours=self.settings.enforce_open_hours,
            ):
                continue
            if cuisine_filter and cuisine_filter not in restaurant["cuisine"].lower():
                continue
            if restaurant["rating"] < min_rating:
                continue

            travel_mins = calculate_travel_minutes(profile, restaurant)
            for dish in sorted(self.catalog.menus[rid], key=lambda x: (x["price"], x["id"])):
                eta = travel_mins + dish["prep_minutes"]
                haystack = f"{restaurant['name']} {restaurant['cuisine']} {dish['name']}".lower()
                if (
                    is_dish_safe(profile, dish)
                    and (not veg or dish["veg_type"] == "veg")
                    and eta <= max_eta
                    and dish["price"] <= price_cap
                    and dish["spice_level"] >= min_spice
                    and all(tok in haystack for tok in query_tokens)
                ):
                    results.append(
                        Match(
                            id=restaurant["id"],
                            name=restaurant["name"],
                            cuisine=restaurant["cuisine"],
                            rating=restaurant["rating"],
                            dish_id=dish["id"],
                            dish_name=dish["name"],
                            price=dish["price"],
                            eta=eta,
                        )
                    )
                    break

        results.sort(key=lambda m: (-m.rating, m.eta, m.price, m.id))
        return results

    def list_restaurants_catalog(
        self,
        uid: str,
        *,
        cuisine: str = "",
        query: str = "",
    ) -> list[RestaurantDetail]:
        """Return local restaurants with sanitized descriptions for REST browsing."""
        with self.db.read_connection() as conn:
            profile, _ = self._load_state(conn, uid)

        cuisine_filter = cuisine.strip().lower()
        query_filter = query.strip().lower()
        items: list[RestaurantDetail] = []
        for restaurant in self.catalog.restaurants.values():
            if restaurant["city"] != profile.city:
                continue
            if cuisine_filter and cuisine_filter not in restaurant["cuisine"].lower():
                continue
            if query_filter and query_filter not in (
                f"{restaurant['name']} {restaurant['cuisine']}".lower()
            ):
                continue
            clean_desc, flagged = sanitize_description(restaurant.get("description", ""))
            items.append(
                RestaurantDetail(
                    id=restaurant["id"],
                    name=restaurant["name"],
                    city=restaurant["city"],
                    cuisine=restaurant["cuisine"],
                    description=clean_desc,
                    rating=restaurant["rating"],
                    open_hours=restaurant["open_hours"],
                    is_open=restaurant["is_open"],
                    price_band=restaurant["price_band"],
                    injection_flagged=flagged,
                )
            )
        items.sort(key=lambda r: (not r.is_open, -r.rating, r.id))
        return items

    def get_menu(self, uid: str, restaurant_id: str) -> list[Dish]:
        """Return diet and allergy compatible dishes for an open local restaurant."""
        with self.db.read_connection() as conn:
            profile, _ = self._load_state(conn, uid)
        restaurant = self.catalog.get_restaurant(restaurant_id)
        if not is_restaurant_available(
            profile,
            restaurant,
            enforce_open_hours=self.settings.enforce_open_hours,
        ):
            raise ValidationError("Restaurant unavailable")
        travel_mins = calculate_travel_minutes(profile, restaurant)
        dishes = [
            Dish(**dish, eta=travel_mins + dish["prep_minutes"])
            for dish in self.catalog.menus[restaurant_id]
            if is_dish_safe(profile, dish)
        ]
        dishes.sort(key=lambda d: (d.price, d.id))
        return dishes

    def add_to_cart(
        self,
        uid: str,
        dish_id: str,
        quantity: int = 1,
        replace: bool = False,
    ) -> Cart:
        """Add, replace, or remove a dish in the user's cart; edits invalidate active previews."""
        with self.db.write_transaction() as conn:
            profile, record = self._load_state(conn, uid)
            if (
                quantity < 0
                or quantity > self.settings.max_item_quantity
                or dish_id not in self.catalog.dishes
            ):
                raise ValidationError("Invalid dish or quantity")

            items = dict(record.get("items", {}))
            if quantity == 0:
                # No-op removal of an absent dish preserves any existing preview.
                if dish_id not in items:
                    cart, _ = self._validate_items(
                        profile, items, preserve_preview_from=record
                    )
                    return cart
                items.pop(dish_id, None)
            else:
                new_qty = quantity if replace else items.get(dish_id, 0) + quantity
                if new_qty > self.settings.max_item_quantity:
                    raise ValidationError(
                        f"Maximum {self.settings.max_item_quantity} units per dish"
                    )
                items[dish_id] = new_qty

            cart, new_record = self._validate_items(
                profile, items, preserve_preview_from=None
            )
            self._save_cart_record(conn, uid, new_record)
            return cart

    def view_cart(self, uid: str) -> Cart:
        """View current cart while preserving any valid unexpired preview."""
        with self.db.read_connection() as conn:
            profile, record = self._load_state(conn, uid)
        cart, _ = self._validate_items(
            profile, record.get("items", {}), preserve_preview_from=record
        )
        return cart

    def preview_order(self, uid: str) -> Cart:
        """Validate cart and issue a single-use five-minute confirmation ID."""
        with self.db.write_transaction() as conn:
            profile, record = self._load_state(conn, uid)
            if not record.get("items"):
                raise ValidationError("Empty cart")
            _, new_record = self._validate_items(
                profile, record["items"], preserve_preview_from=None
            )
            new_record["confirmation_id"] = generate_token(24)
            new_record["expires_at"] = time.time() + self.settings.preview_ttl_seconds
            self._save_cart_record(conn, uid, new_record)
            return _to_public_cart(new_record)

    def approve_order(
        self,
        uid: str,
        confirmation_id: str,
        *,
        approve_budget: bool = False,
        confirm_again: bool = False,
    ) -> ApprovalResponse:
        """Record out-of-band human approval for the active preview (REST only, never MCP)."""
        with self.db.write_transaction() as conn:
            profile, record = self._load_state(conn, uid)
            stored_cid = record.get("confirmation_id")
            expires_at = record.get("expires_at")
            if (
                not stored_cid
                or not expires_at
                or not constant_time_equals(stored_cid, confirmation_id)
                or time.time() >= float(expires_at)
            ):
                raise ConflictError("Preview missing, changed or expired")
            fresh_cart, _ = self._validate_items(
                profile, record.get("items", {}), preserve_preview_from=record
            )
            if fresh_cart.total != int(record.get("total", -1)):
                raise ConflictError("Preview total changed; please preview again")
            if fresh_cart.over_budget and not approve_budget:
                raise ValidationError("Explicit budget override approval required")
            if fresh_cart.extra_confirmation and not confirm_again:
                raise ValidationError("Explicit extra confirmation above INR 2000 required")

            record["server_approved"] = True
            record["server_budget_approved"] = bool(approve_budget)
            record["server_extra_confirmed"] = bool(confirm_again)
            self._save_cart_record(conn, uid, record)
            return ApprovalResponse(
                confirmation_id=stored_cid,
                approved=True,
                approve_budget=bool(approve_budget),
                confirm_again=bool(confirm_again),
                expires_at=float(expires_at),
            )

    def _build_snapshot(
        self, profile: Profile, items: dict[str, int]
    ) -> dict[str, Any]:
        line_items: list[dict[str, Any]] = []
        restaurant_id: str | None = None
        max_prep = 0
        for dish_id, qty in items.items():
            dish = self.catalog.dishes[dish_id]
            restaurant_id = dish["restaurant_id"]
            max_prep = max(max_prep, int(dish["prep_minutes"]))
            line_items.append(
                OrderLineItem(
                    dish_id=dish_id,
                    name=dish["name"],
                    unit_price=dish["price"],
                    quantity=qty,
                    line_total=dish["price"] * qty,
                ).model_dump()
            )
        restaurant = self.catalog.restaurants[restaurant_id] if restaurant_id else None
        eta = (
            calculate_travel_minutes(profile, restaurant) + max_prep
            if restaurant
            else None
        )
        return {
            "restaurant_id": restaurant_id,
            "restaurant_name": restaurant["name"] if restaurant else None,
            "delivery_address": profile.address,
            "eta": eta,
            "line_items": line_items,
        }

    def place_order(
        self,
        uid: str,
        confirmation_id: str,
        *,
        approve_budget: bool = False,
        confirm_again: bool = False,
    ) -> Order:
        """Atomically verify preview, approvals, and eligibility, create order, and clear cart."""
        with self.db.write_transaction() as conn:
            profile, record = self._load_state(conn, uid)
            stored_cid = record.get("confirmation_id")
            expires_at = record.get("expires_at")
            if (
                not stored_cid
                or not expires_at
                or not constant_time_equals(stored_cid, confirmation_id)
                or time.time() >= float(expires_at)
            ):
                raise ConflictError("Preview missing, changed or expired")

            fresh_cart, _ = self._validate_items(
                profile, record.get("items", {}), preserve_preview_from=None
            )
            if fresh_cart.total != int(record.get("total", -1)):
                raise ConflictError("Review total and ask for additional approval")

            if self.settings.require_server_approval:
                if not record.get("server_approved"):
                    raise ForbiddenError("Out-of-band human approval required")
                budget_ok = bool(record.get("server_budget_approved"))
                extra_ok = bool(record.get("server_extra_confirmed"))
            else:
                budget_ok = approve_budget or bool(record.get("server_budget_approved"))
                extra_ok = confirm_again or bool(record.get("server_extra_confirmed"))

            if (fresh_cart.over_budget and not budget_ok) or (
                fresh_cart.extra_confirmation and not extra_ok
            ):
                raise ValidationError("Review total and ask for additional approval")

            oid = secrets.token_hex(12)
            snapshot = self._build_snapshot(profile, fresh_cart.items)
            conn.execute(
                "INSERT INTO orders(id, uid, cart, created, cancelled, snapshot) VALUES(?,?,?,?,0,?)",
                (
                    oid,
                    uid,
                    fresh_cart.model_dump_json(),
                    time.time(),
                    json.dumps(snapshot),
                ),
            )
            self._save_cart_record(conn, uid, _default_cart_record())

            return Order(
                order_id=oid,
                cart=fresh_cart,
                status="PLACED",
                restaurant_id=snapshot["restaurant_id"],
                restaurant_name=snapshot["restaurant_name"],
                delivery_address=snapshot["delivery_address"],
                eta=snapshot["eta"],
                line_items=[OrderLineItem(**item) for item in snapshot["line_items"]],
            )

    def _hydrate_order(
        self,
        order_id: str,
        cart_json: str,
        created: float,
        cancelled: int,
        snapshot_json: str | None,
    ) -> Order:
        stage = max(0, min(4, int((time.time() - created) // self.settings.order_stage_seconds)))
        status = "CANCELLED" if cancelled else ORDER_STATUSES[stage]
        snapshot = json.loads(snapshot_json) if snapshot_json else {}
        return Order(
            order_id=order_id,
            cart=Cart.model_validate_json(cart_json),
            status=status,
            restaurant_id=snapshot.get("restaurant_id"),
            restaurant_name=snapshot.get("restaurant_name"),
            delivery_address=snapshot.get("delivery_address"),
            eta=snapshot.get("eta"),
            line_items=[
                OrderLineItem(**item) for item in snapshot.get("line_items", [])
            ],
        )

    def track_order(self, uid: str, order_id: str) -> Order:
        """Read simulated order status without acquiring a write lock."""
        with self.db.read_connection() as conn:
            row = conn.execute(
                "SELECT cart, created, cancelled, snapshot FROM orders WHERE id=? AND uid=?",
                (order_id, uid),
            ).fetchone()
        if not row:
            raise NotFoundError("Order not found")
        cart_json, created, cancelled, snapshot_json = row
        return self._hydrate_order(order_id, cart_json, created, cancelled, snapshot_json)

    def cancel_order(self, uid: str, order_id: str) -> Order:
        """Cancel an order before stage 2 (PREPARING)."""
        with self.db.write_transaction() as conn:
            row = conn.execute(
                "SELECT cart, created, cancelled, snapshot FROM orders WHERE id=? AND uid=?",
                (order_id, uid),
            ).fetchone()
            if not row:
                raise NotFoundError("Order not found")
            cart_json, created, cancelled, snapshot_json = row
            stage = max(
                0, min(4, int((time.time() - created) // self.settings.order_stage_seconds))
            )
            if not cancelled:
                if stage >= 2:
                    raise ConflictError("Too late to cancel")
                conn.execute(
                    "UPDATE orders SET cancelled=1 WHERE id=? AND uid=?",
                    (order_id, uid),
                )
                cancelled = 1
            return self._hydrate_order(order_id, cart_json, created, cancelled, snapshot_json)

    def list_orders(self, uid: str) -> list[Order]:
        """List all orders belonging to the authenticated user, newest first."""
        with self.db.read_connection() as conn:
            rows = conn.execute(
                "SELECT id, cart, created, cancelled, snapshot FROM orders WHERE uid=? ORDER BY created DESC",
                (uid,),
            ).fetchall()
        return [
            self._hydrate_order(order_id, cart_json, created, cancelled, snapshot_json)
            for order_id, cart_json, created, cancelled, snapshot_json in rows
        ]
