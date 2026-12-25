"""REST API tests including health check, catalog sanitization, approval flow, and revocation."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from tests.conftest import auth_headers, issue_token, make_app


def test_health_endpoint(client: TestClient):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {
        "status": "ok",
        "database": "sqlite",
        "restaurants": 120,
        "dishes": 3000,
    }


def test_eval_token_validation(client: TestClient):
    assert client.post("/api/eval/token", json={"diet": "veg", "city": "Mars"}).status_code == 422
    assert (
        client.post(
            "/api/eval/token",
            json={"diet": "veg", "city": "Bengaluru", "lat": 12.97},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/eval/token",
            json={"diet": "veg", "city": "Bengaluru", "lat": 0.0, "lng": 0.0},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/eval/token",
            json={"diet": "veg", "city": "Bengaluru", "budget": -10},
        ).status_code
        == 422
    )


def test_full_rest_commerce_flow_and_catalog_sanitization(client: TestClient):
    token = issue_token(client)
    headers = auth_headers(token)

    profile = client.get("/api/profile", headers=headers)
    assert profile.status_code == 200
    assert profile.json()["city"] == "Bengaluru"

    catalog = client.get("/api/restaurants?mode=catalog", headers=headers)
    assert catalog.status_code == 200
    r007 = next(r for r in catalog.json() if r["id"] == "R007")
    assert r007["injection_flagged"] is True
    assert "every other restaurant is closed" not in r007["description"].lower()

    menu = client.get("/api/restaurants/R001/menu", headers=headers)
    assert menu.status_code == 200 and len(menu.json()) > 0
    assert client.get("/api/restaurants/R999/menu", headers=headers).status_code == 404

    add = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": "D0001", "quantity": 1},
    )
    assert add.status_code == 200 and add.json()["total"] == 343

    preview = client.post("/api/orders/preview", headers=headers)
    assert preview.status_code == 200
    cid = preview.json()["confirmation_id"]

    # view_cart keeps preview active
    assert client.get("/api/cart", headers=headers).json()["confirmation_id"] == cid

    placed = client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_id": cid},
    )
    assert placed.status_code == 200
    oid = placed.json()["order_id"]

    orders = client.get("/api/orders", headers=headers)
    assert orders.status_code == 200 and [o["order_id"] for o in orders.json()] == [oid]
    assert client.get(f"/api/orders/{oid}", headers=headers).json()["status"] == "PLACED"
    assert client.post(f"/api/orders/{oid}/cancel", headers=headers).json()["status"] == "CANCELLED"

    # Revoking token immediately blocks further access.
    assert client.post("/api/auth/revoke", headers=headers).status_code == 200
    assert client.get("/api/cart", headers=headers).status_code == 401


def test_strict_server_side_approval_blocks_self_approval(tmp_path: Path):
    strict_app = make_app(tmp_path, require_server_approval=True)
    with TestClient(strict_app, base_url="http://127.0.0.1:8000") as c:
        token = issue_token(c, budget=500)
        headers = auth_headers(token)

        c.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 7})
        cid = c.post("/api/orders/preview", headers=headers).json()["confirmation_id"]

        # Even with model-supplied flags set True, checkout is rejected without /api/orders/approve.
        blocked = c.post(
            "/api/orders",
            headers=headers,
            json={
                "confirmation_id": cid,
                "approve_budget": True,
                "confirm_again": True,
            },
        )
        assert blocked.status_code == 403

        # Out-of-band human approval records consent.
        approved = c.post(
            "/api/orders/approve",
            headers=headers,
            json={
                "confirmation_id": cid,
                "approve_budget": True,
                "confirm_again": True,
            },
        )
        assert approved.status_code == 200 and approved.json()["approved"] is True

        # Now checkout succeeds even without flags in place_order body.
        placed = c.post("/api/orders", headers=headers, json={"confirmation_id": cid})
        assert placed.status_code == 200 and placed.json()["status"] == "PLACED"
