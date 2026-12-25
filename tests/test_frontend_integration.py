"""Tests for frontend-integration endpoints and static SPA serving."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from tests.conftest import auth_headers, make_app


def test_state_menu_mcp_token_revoke_others_and_spa_index(tmp_path: Path):
    app = make_app(tmp_path)
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        # Built client/dist index served cleanly at /.
        root = c.get("/")
        assert root.status_code == 200
        assert "Twiggy Genie" in root.text

        # Signup account.
        signup = c.post(
            "/api/auth/signup",
            json={
                "email": "ui@example.com",
                "password": "UiPassword!123",
                "profile": {
                    "diet": "veg",
                    "allergens": ["peanut"],
                    "city": "Bengaluru",
                    "budget": 500,
                    "address": "HSR Layout",
                },
            },
        )
        assert signup.status_code == 200
        h1 = auth_headers(signup.json()["token"])

        # /api/state returns email, profile, cart, orders, and 120/3000 catalog counts.
        st = c.get("/api/state", headers=h1)
        assert st.status_code == 200
        sdata = st.json()
        assert sdata["email"] == "ui@example.com"
        assert sdata["catalog_counts"] == {"restaurants": 120, "dishes": 3000}

        # /api/menu returns all 3000 dishes annotated with available/eligible flags.
        menu = c.get("/api/menu", headers=h1)
        assert menu.status_code == 200
        dishes = menu.json()
        assert len(dishes) == 3000
        assert len({d["restaurant_id"] for d in dishes}) == 120
        d0002 = next(d for d in dishes if d["id"] == "D0002")  # Chettinad Chicken
        assert d0002["eligible"] is False
        d0010 = next(d for d in dishes if d["id"] == "D0010")  # peanut
        assert d0010["eligible"] is False
        d0305 = next(d for d in dishes if d["id"] == "D0305")  # closed R013
        assert d0305["available"] is False

        # Connect AI: issue a second MCP token linked to same account, then revoke others.
        t2 = c.post("/api/auth/mcp-token", headers=h1)
        assert t2.status_code == 200
        h2 = auth_headers(t2.json()["token"])
        assert c.get("/api/profile", headers=h2).status_code == 200

        revoked = c.post("/api/auth/revoke-others", headers=h1)
        assert revoked.status_code == 200 and revoked.json()["revoked"] == 1
        assert c.get("/api/profile", headers=h2).status_code == 401
        assert c.get("/api/profile", headers=h1).status_code == 200
