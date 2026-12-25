"""Tests for Phase 2B authentication, persistent accounts, Alembic migrations, and isolation."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text

from app.core.config import normalize_database_url
from tests.conftest import auth_headers, make_app


def _sample_profile(**overrides):
    data = {
        "diet": "veg",
        "allergens": ["peanut"],
        "city": "Bengaluru",
        "budget": 600,
        "address": "MG Road, Bengaluru",
    }
    data.update(overrides)
    return data


def test_normalize_database_url_for_supabase():
    assert normalize_database_url("postgres://u:p@host:5432/db") == "postgresql+psycopg://u:p@host:5432/db"
    assert normalize_database_url("postgresql://u:p@host:5432/db?sslmode=require") == (
        "postgresql+psycopg://u:p@host:5432/db?sslmode=require"
    )
    # Handles unencoded '@' inside Supabase password without corrupting hostname.
    assert normalize_database_url("postgresql://user:p@ss@host.example.com:6543/postgres") == (
        "postgresql+psycopg://user:p%40ss@host.example.com:6543/postgres"
    )
    assert normalize_database_url("sqlite:///twiggy.db") == "sqlite:///twiggy.db"


def test_signup_login_logout_and_persistence_across_sessions(tmp_path: Path):
    app = make_app(tmp_path)
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        # 1. Signup
        signup = c.post(
            "/api/auth/signup",
            json={
                "email": "Riya@Example.com",
                "password": "StrongPassword!123",
                "display_name": "Riya",
                "profile": _sample_profile(),
            },
        )
        assert signup.status_code == 200, signup.text
        token1 = signup.json()["token"]
        h1 = auth_headers(token1)
        assert signup.json()["account"]["email"] == "riya@example.com"

        # Verify raw password is NEVER stored in the DB.
        with app.state.db.read_session() as session:
            pw_hash = session.execute(
                text("SELECT password_hash FROM accounts WHERE email='riya@example.com'")
            ).scalar_one()
        assert "StrongPassword!123" not in pw_hash
        assert pw_hash.startswith("$argon2id$")

        # Duplicate email rejected.
        dup = c.post(
            "/api/auth/signup",
            json={
                "email": "riya@example.com",
                "password": "AnotherPassword!123",
                "profile": _sample_profile(),
            },
        )
        assert dup.status_code == 409

        # Update persistent profile and add item to cart.
        updated = c.put(
            "/api/profile",
            headers=h1,
            json=_sample_profile(address="Indiranagar 100ft Rd", budget=800, allergens=["milk"]),
        )
        assert updated.status_code == 200
        c.post("/api/cart/items", headers=h1, json={"dish_id": "D0001", "quantity": 1})

        # Place one order via preview + out-of-band confirm.
        cid = c.post("/api/orders/preview", headers=h1).json()["confirmation_id"]
        order = c.post("/api/orders/confirm", headers=h1, json={"confirmation_id": cid})
        assert order.status_code == 200
        oid = order.json()["order_id"]

        # Put another item in cart to test cart persistence across logout/login.
        c.post("/api/cart/items", headers=h1, json={"dish_id": "D0001", "quantity": 2})

        # Logout revokes session 1 immediately.
        assert c.post("/api/auth/logout", headers=h1).status_code == 200
        assert c.get("/api/cart", headers=h1).status_code == 401

        # Wrong password rejected.
        bad_login = c.post(
            "/api/auth/login",
            json={"email": "riya@example.com", "password": "WrongPassword"},
        )
        assert bad_login.status_code == 401

        # Re-login gets a fresh session token with ALL persistent state intact.
        login = c.post(
            "/api/auth/login",
            json={"email": "riya@example.com", "password": "StrongPassword!123"},
        )
        assert login.status_code == 200
        h2 = auth_headers(login.json()["token"])

        me = c.get("/api/auth/me", headers=h2)
        assert me.status_code == 200
        assert me.json()["profile"]["address"] == "Indiranagar 100ft Rd"
        assert me.json()["profile"]["budget"] == 800
        assert c.get("/api/cart", headers=h2).json()["items"] == {"D0001": 2}
        orders = c.get("/api/orders", headers=h2).json()
        assert [o["order_id"] for o in orders] == [oid]


def test_cross_account_isolation(tmp_path: Path):
    app = make_app(tmp_path)
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        t_a = c.post(
            "/api/auth/signup",
            json={
                "email": "alice@example.com",
                "password": "PasswordAlice!123",
                "profile": _sample_profile(),
            },
        ).json()["token"]
        t_b = c.post(
            "/api/auth/signup",
            json={
                "email": "bob@example.com",
                "password": "PasswordBob!123",
                "profile": _sample_profile(),
            },
        ).json()["token"]

        h_a, h_b = auth_headers(t_a), auth_headers(t_b)
        c.post("/api/cart/items", headers=h_a, json={"dish_id": "D0001", "quantity": 1})
        cid = c.post("/api/orders/preview", headers=h_a).json()["confirmation_id"]
        oid = c.post("/api/orders/confirm", headers=h_a, json={"confirmation_id": cid}).json()["order_id"]

        assert c.get("/api/cart", headers=h_b).json()["items"] == {}
        assert c.get("/api/orders", headers=h_b).json() == []
        assert c.get(f"/api/orders/{oid}", headers=h_b).status_code == 404
        assert c.post(f"/api/orders/{oid}/cancel", headers=h_b).status_code == 404


def test_confirm_endpoint_enforces_extra_confirmation_above_2000(tmp_path: Path):
    app = make_app(tmp_path, require_server_approval=True)
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        t = c.post(
            "/api/auth/signup",
            json={
                "email": "bulk@example.com",
                "password": "BulkPassword!123",
                "profile": _sample_profile(budget=500),
            },
        ).json()["token"]
        h = auth_headers(t)
        c.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 7})  # ₹2401
        cid = c.post("/api/orders/preview", headers=h).json()["confirmation_id"]

        assert c.post("/api/orders/confirm", headers=h, json={"confirmation_id": cid}).status_code == 400
        assert (
            c.post(
                "/api/orders/confirm",
                headers=h,
                json={"confirmation_id": cid, "approve_budget": True},
            ).status_code
            == 400
        )
        ok = c.post(
            "/api/orders/confirm",
            headers=h,
            json={"confirmation_id": cid, "approve_budget": True, "confirm_again": True},
        )
        assert ok.status_code == 200 and ok.json()["status"] == "PLACED"


def test_alembic_upgrade_head_on_legacy_sqlite_preserves_rows(tmp_path: Path):
    db_file = tmp_path / "alembic_legacy.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE users(uid TEXT PRIMARY KEY, profile TEXT, cart TEXT)")
    conn.execute(
        "CREATE TABLE orders(id TEXT PRIMARY KEY, uid TEXT, cart TEXT, created REAL, cancelled INTEGER)"
    )
    conn.execute(
        "INSERT INTO users VALUES(?,?,?)",
        (
            "legacy_user_1",
            '{"diet":"veg","allergens":[],"city":"Bengaluru","budget":500}',
            '{"items":{},"total":0,"over_budget":false,"extra_confirmation":false}',
        ),
    )
    conn.commit()
    conn.close()

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_file.as_posix()}")
    command.upgrade(cfg, "head")

    conn = sqlite3.connect(str(db_file))
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    existing_uid = conn.execute("SELECT uid FROM users WHERE uid='legacy_user_1'").fetchone()
    conn.close()

    assert existing_uid == ("legacy_user_1",)
    assert {"accounts", "users", "orders", "conversations", "conversation_messages"}.issubset(tables)
