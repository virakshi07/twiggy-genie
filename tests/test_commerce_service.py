"""Service-layer tests covering bug fixes, guardrails, order lifecycle, and DB migration."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import pytest
from sqlalchemy import inspect, text

from app.core.database import DatabaseManager
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.models.schemas import Profile
from app.services.commerce_service import CommerceService
from tests.conftest import make_app


def _setup_user(app, **profile_overrides) -> tuple[str, CommerceService]:
    data = {"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"], "budget": 500}
    data.update(profile_overrides)
    token = app.state.auth_service.issue_eval_token(Profile(**data))
    uid = app.state.auth_service.authenticate(token)
    return uid, app.state.commerce_service


def test_search_restaurants_includes_spice_level_zero_by_default(tmp_path: Path):
    app = make_app(tmp_path)
    app.state.db.init_db()
    uid, svc = _setup_user(app)

    default_matches = svc.search_restaurants(uid, max_price=500)
    r007 = next(m for m in default_matches if m.id == "R007")
    assert r007.dish_id == "D0151"
    assert r007.price == 148
    assert r007.dish_name == "Rasmalai"

    spicy_matches = svc.search_restaurants(uid, max_price=500, min_spice=4)
    assert all(
        app.state.catalog.dishes[m.dish_id]["spice_level"] >= 4 for m in spicy_matches
    )
    sort_keys = [(-m.rating, m.eta, m.price, m.id) for m in default_matches]
    assert sort_keys == sorted(sort_keys)


def test_get_menu_not_found_closed_and_wrong_city(tmp_path: Path):
    app = make_app(tmp_path)
    app.state.db.init_db()
    uid, svc = _setup_user(app)

    with pytest.raises(NotFoundError, match="Restaurant not found"):
        svc.get_menu(uid, "R999")

    with pytest.raises(ValidationError, match="Restaurant unavailable"):
        svc.get_menu(uid, "R013")  # closed

    with pytest.raises(ValidationError, match="Restaurant unavailable"):
        svc.get_menu(uid, "R002")  # Mumbai


def test_view_cart_preserves_active_preview_and_clears_when_expired(tmp_path: Path):
    app = make_app(tmp_path)
    app.state.db.init_db()
    uid, svc = _setup_user(app)

    svc.add_to_cart(uid, "D0001", quantity=1)
    preview = svc.preview_order(uid)
    assert preview.confirmation_id is not None

    viewed = svc.view_cart(uid)
    assert viewed.confirmation_id == preview.confirmation_id
    assert viewed.expires_at == preview.expires_at

    # No-op removal of absent dish must NOT invalidate active preview.
    noop = svc.add_to_cart(uid, "D0005", quantity=0)
    assert noop.confirmation_id == preview.confirmation_id

    # Force expiry in DB and confirm view_cart hides expired confirmation_id.
    with app.state.db.write_session() as session:
        raw_str = session.execute(
            text("SELECT cart FROM users WHERE uid=:uid"), {"uid": uid}
        ).scalar_one()
        raw = json.loads(raw_str)
        raw["expires_at"] = time.time() - 10
        session.execute(
            text("UPDATE users SET cart=:cart WHERE uid=:uid"),
            {"cart": json.dumps(raw), "uid": uid},
        )

    after_expiry = svc.view_cart(uid)
    assert after_expiry.confirmation_id is None
    assert after_expiry.expires_at is None


def test_cart_quantity_bounds_and_single_restaurant_rule(tmp_path: Path):
    app = make_app(tmp_path)
    app.state.db.init_db()
    uid, svc = _setup_user(app)

    with pytest.raises(ValidationError):
        svc.add_to_cart(uid, "D0001", quantity=51)

    svc.add_to_cart(uid, "D0001", quantity=40)
    with pytest.raises(ValidationError):
        svc.add_to_cart(uid, "D0001", quantity=15)

    # Dish from a different restaurant (R007 vs R001) rejected.
    with pytest.raises(ValidationError, match="Choose one restaurant"):
        svc.add_to_cart(uid, "D0151", quantity=1)


def test_order_snapshot_and_lifecycle_cancellation(tmp_path: Path):
    app = make_app(tmp_path)
    app.state.db.init_db()
    uid, svc = _setup_user(app, address="Indiranagar, Bengaluru", budget=500)

    svc.add_to_cart(uid, "D0001", quantity=1)
    preview = svc.preview_order(uid)
    order = svc.place_order(uid, preview.confirmation_id)

    assert order.status == "PLACED"
    assert order.restaurant_id == "R001"
    assert order.restaurant_name == "Chaat Hub 1"
    assert order.delivery_address == "Indiranagar, Bengaluru"
    assert order.eta is not None and order.eta > 0
    assert len(order.line_items) == 1
    assert order.line_items[0].dish_id == "D0001"
    assert order.line_items[0].line_total == order.cart.total

    assert svc.track_order(uid, order.order_id).status == "PLACED"
    with app.state.db.write_session() as session:
        session.execute(
            text("UPDATE orders SET created=:ts WHERE id=:oid"),
            {"ts": time.time() - 35, "oid": order.order_id},
        )
    assert svc.track_order(uid, order.order_id).status == "ACCEPTED"

    with app.state.db.write_session() as session:
        session.execute(
            text("UPDATE orders SET created=:ts WHERE id=:oid"),
            {"ts": time.time() - 65, "oid": order.order_id},
        )
    assert svc.track_order(uid, order.order_id).status == "PREPARING"

    with pytest.raises(ConflictError, match="Too late to cancel"):
        svc.cancel_order(uid, order.order_id)

    with app.state.db.write_session() as session:
        session.execute(
            text("UPDATE orders SET created=:ts WHERE id=:oid"),
            {"ts": time.time() - 125, "oid": order.order_id},
        )
    assert svc.track_order(uid, order.order_id).status == "DELIVERED"
    assert len(svc.list_orders(uid)) == 1


def test_budget_and_over_2000_thresholds(tmp_path: Path):
    app = make_app(tmp_path)
    app.state.db.init_db()
    uid, svc = _setup_user(app, budget=500)

    cart = svc.add_to_cart(uid, "D0001", quantity=7)  # 7 * 343 = 2401
    assert cart.over_budget is True
    assert cart.extra_confirmation is True

    preview = svc.preview_order(uid)
    with pytest.raises(ValidationError):
        svc.place_order(uid, preview.confirmation_id)
    with pytest.raises(ValidationError):
        svc.place_order(uid, preview.confirmation_id, approve_budget=True)
    with pytest.raises(ValidationError):
        svc.place_order(uid, preview.confirmation_id, confirm_again=True)

    order = svc.place_order(
        uid,
        preview.confirmation_id,
        approve_budget=True,
        confirm_again=True,
    )
    assert order.status == "PLACED"


def test_legacy_phase1_sqlite_migration(tmp_path: Path):
    db_path = str(tmp_path / "legacy.db")
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE users(uid TEXT PRIMARY KEY, profile TEXT, cart TEXT)")
    conn.execute(
        "CREATE TABLE orders(id TEXT PRIMARY KEY, uid TEXT, cart TEXT, created REAL, cancelled INTEGER)"
    )
    conn.execute(
        "INSERT INTO users VALUES(?,?,?)",
        (
            "legacy_uid",
            '{"diet":"veg","allergens":[],"city":"Bengaluru","budget":500}',
            '{"items":{},"total":0,"over_budget":false,"extra_confirmation":false}',
        ),
    )
    conn.commit()
    conn.close()

    db = DatabaseManager(db_path)
    db.init_db()
    db.init_db()  # idempotent second run

    with db.engine.connect() as read_conn:
        insp = inspect(read_conn)
        user_cols = {c["name"] for c in insp.get_columns("users")}
        order_cols = {c["name"] for c in insp.get_columns("orders")}
        tables = set(insp.get_table_names())
    assert {"account_id", "created_at", "expires_at", "revoked"}.issubset(user_cols)
    assert {"account_id", "snapshot"}.issubset(order_cols)
    assert {"accounts", "conversations", "conversation_messages"}.issubset(tables)
    db.dispose()
