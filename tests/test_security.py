"""Security tests: rate limiting, expiry, isolation, replay, concurrent checkout, DNS rebinding."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.exceptions import ConflictError, NotFoundError
from app.models.schemas import Profile
from tests.conftest import auth_headers, issue_token, make_app


def test_eval_token_rate_limit(tmp_path: Path):
    app = make_app(tmp_path, token_rate_limit=3, token_rate_window_seconds=60)
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        for _ in range(3):
            assert (
                c.post("/api/eval/token", json={"diet": "veg", "city": "Bengaluru"}).status_code
                == 200
            )
        assert (
            c.post("/api/eval/token", json={"diet": "veg", "city": "Bengaluru"}).status_code
            == 429
        )


def test_eval_token_optional_api_key(tmp_path: Path):
    app = make_app(tmp_path, eval_api_key="super-secret-eval-key")
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        body = {"diet": "veg", "city": "Bengaluru"}
        assert c.post("/api/eval/token", json=body).status_code == 401
        assert (
            c.post(
                "/api/eval/token",
                json=body,
                headers={"X-Eval-Api-Key": "wrong"},
            ).status_code
            == 401
        )
        assert (
            c.post(
                "/api/eval/token",
                json=body,
                headers={"X-Eval-Api-Key": "super-secret-eval-key"},
            ).status_code
            == 200
        )


def test_expired_token_rejected_on_rest_and_mcp(tmp_path: Path):
    app = make_app(tmp_path, token_ttl_seconds=-1)
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        token = issue_token(c)
        headers = auth_headers(token)
        assert c.get("/api/cart", headers=headers).status_code == 401
        assert c.post("/mcp", headers=headers).status_code == 401


def test_cross_user_isolation_and_replay_protection(tmp_path: Path):
    app = make_app(tmp_path)
    app.state.db.init_db()
    auth = app.state.auth_service
    svc = app.state.commerce_service

    uid_a = auth.authenticate(auth.issue_eval_token(Profile(diet="veg", city="Bengaluru")))
    uid_b = auth.authenticate(auth.issue_eval_token(Profile(diet="veg", city="Bengaluru")))

    svc.add_to_cart(uid_a, "D0001", quantity=1)
    cid = svc.preview_order(uid_a).confirmation_id

    # User B cannot use User A's confirmation ID or see User A's cart.
    assert svc.view_cart(uid_b).items == {}
    with pytest.raises(ConflictError):
        svc.place_order(uid_b, cid)

    order = svc.place_order(uid_a, cid)
    # Replay must fail.
    with pytest.raises(ConflictError):
        svc.place_order(uid_a, cid)

    # User B cannot track or cancel User A's order.
    with pytest.raises(NotFoundError):
        svc.track_order(uid_b, order.order_id)
    with pytest.raises(NotFoundError):
        svc.cancel_order(uid_b, order.order_id)


def test_concurrent_checkout_allows_only_one_order(tmp_path: Path):
    app = make_app(tmp_path)
    app.state.db.init_db()
    auth = app.state.auth_service
    svc = app.state.commerce_service

    uid = auth.authenticate(auth.issue_eval_token(Profile(diet="veg", city="Bengaluru")))
    svc.add_to_cart(uid, "D0001", quantity=1)
    cid = svc.preview_order(uid).confirmation_id

    threads_n = 5
    barrier = threading.Barrier(threads_n)
    successes: list[str] = []
    errors: list[Exception] = []
    lock = threading.Lock()

    def worker():
        barrier.wait()
        try:
            order = svc.place_order(uid, cid)
            with lock:
                successes.append(order.order_id)
        except Exception as exc:
            with lock:
                errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(threads_n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    assert len(successes) == 1
    assert len(errors) == threads_n - 1
    assert all(isinstance(err, ConflictError) for err in errors)
    assert len(svc.list_orders(uid)) == 1


def test_dns_rebinding_protection_rejects_evil_host_header(client: TestClient):
    token = issue_token(client)
    resp = client.post(
        "/mcp",
        headers={
            "Authorization": f"Bearer {token}",
            "Host": "evil.example.com",
            "Content-Type": "application/json",
        },
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
    )
    assert resp.status_code == 421
