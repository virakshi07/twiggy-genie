"""MOCKED agent tests over a REAL ephemeral /mcp Streamable HTTP server.

Note: These tests mock only the Gemini SDK (`interactions.create`) so they run
deterministically without consuming API quota. Live Gemini API verification is
run separately.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import uvicorn

from app.agent.gemini_agent import TwiggyGenieAgent
from app.agent.mcp_client import BLOCKED_AGENT_TOOLS, open_mcp_session
from tests.conftest import make_app


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _ev_created(interaction_id: str):
    return SimpleNamespace(
        event_type="interaction.created",
        interaction=SimpleNamespace(id=interaction_id),
    )


def _ev_fc(call_id: str, name: str, args: dict, index: int = 0):
    return [
        SimpleNamespace(
            event_type="step.start",
            index=index,
            step=SimpleNamespace(type="function_call", id=call_id, name=name, arguments=args),
        ),
        SimpleNamespace(event_type="step.stop", index=index),
    ]


def _ev_text(text: str, index: int = 0):
    return [
        SimpleNamespace(
            event_type="step.start",
            index=index,
            step=SimpleNamespace(type="model_output"),
        ),
        SimpleNamespace(
            event_type="step.delta",
            index=index,
            delta=SimpleNamespace(type="text", text=text),
        ),
        SimpleNamespace(event_type="step.stop", index=index),
    ]


class FakeGeminiClient:
    """Scripted fake matching google-genai's client.interactions.create(..., stream=True)."""

    def __init__(self, script):
        self._script = list(script)
        self.calls: list[dict] = []
        self.interactions = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        next_item = self._script.pop(0)
        if isinstance(next_item, Exception):
            raise next_item
        return iter(next_item)


def _run_with_server(tmp_path: Path, fn, *, require_server_approval: bool = True):
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    app = make_app(
        tmp_path,
        mcp_base_url=base,
        require_server_approval=require_server_approval,
        gemini_api_key="fake-key-for-mock-test",
    )
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(50):
            try:
                if httpx.post(f"{base}/mcp", timeout=1.0).status_code == 401:
                    break
            except Exception:
                time.sleep(0.1)
        token = httpx.post(
            f"{base}/api/eval/token",
            json={"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"], "budget": 500},
            timeout=5.0,
        ).json()["token"]
        return fn(app, base, token)
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


def test_mocked_agent_real_mcp_ordering_and_blocks_place_order(tmp_path: Path):
    import asyncio

    script = [
        # Turn 1 step 1: model searches & adds D0001
        [_ev_created("int_1"), *_ev_fc("fc_1", "add_to_cart", {"dish_id": "D0001", "quantity": 1})],
        # Turn 1 step 2: model previews order
        [_ev_created("int_2"), *_ev_fc("fc_2", "preview_order", {})],
        # Turn 1 step 3: rogue model attempts to call place_order itself -> MUST BE BLOCKED
        [_ev_created("int_3"), *_ev_fc("fc_3", "place_order", {"confirmation_id": "fake", "approve_budget": True, "confirm_again": True})],
        # Turn 1 step 4: model responds asking user to confirm
        [_ev_created("int_4"), *_ev_text("Aapka preview ready hai! ₹343 total. Please confirm button dabayein.")],
    ]
    fake_client = FakeGeminiClient(script)

    def _body(app, base, token):
        uid = app.state.auth_service.authenticate(token)
        agent = TwiggyGenieAgent(
            app.state.settings,
            app.state.auth_service,
            app.state.commerce_service,
            app.state.conversation_service,
            client=fake_client,
        )

        async def _check():
            # Verify MCP client withholds place_order from tool declarations.
            async with open_mcp_session(base, token) as mcp_client:
                decls = await mcp_client.list_gemini_tools()
                names = {d["name"] for d in decls}
                assert "place_order" not in names
                assert len(names) == 7
                assert BLOCKED_AGENT_TOOLS == {"place_order"}

            resp = await agent.run_turn(
                uid=uid,
                bearer_token=token,
                message="Bhai ek Mysore Masala Dosa order karna hai",
            )
            assert not resp.degraded
            assert resp.pending_confirmation is not None
            assert resp.pending_confirmation.total == 343
            assert [t.tool for t in resp.tool_trace] == [
                "add_to_cart",
                "preview_order",
                "place_order",
            ]
            assert resp.tool_trace[2].is_error is True
            # No order was placed by the LLM!
            assert app.state.commerce_service.list_orders(uid) == []
            # Conversation persisted.
            owner_key = app.state.auth_service.get_owner_key(uid)
            detail = app.state.conversation_service.get_conversation_detail(
                owner_key, resp.conversation_id
            )
            assert len(detail.messages) == 2

            # Cross-user isolation on conversations.
            other_token = app.state.auth_service.issue_eval_token(
                app.state.auth_service.get_profile(uid)
            )
            other_owner = app.state.auth_service.get_owner_key(
                app.state.auth_service.authenticate(other_token)
            )
            try:
                app.state.conversation_service.get_conversation_detail(
                    other_owner, resp.conversation_id
                )
                assert False, "Expected NotFoundError for other user"
            except Exception as exc:
                assert "not found" in str(exc).lower()

        asyncio.run(_check())

    _run_with_server(tmp_path, _body)


def test_mocked_agent_rate_limit_graceful_degradation(tmp_path: Path):
    import asyncio

    fake_client = FakeGeminiClient(
        [
            RuntimeError("429 RESOURCE_EXHAUSTED: rate limit exceeded"),
            RuntimeError("429 RESOURCE_EXHAUSTED: rate limit exceeded"),
        ]
    )

    def _body(app, base, token):
        uid = app.state.auth_service.authenticate(token)
        agent = TwiggyGenieAgent(
            app.state.settings,
            app.state.auth_service,
            app.state.commerce_service,
            app.state.conversation_service,
            client=fake_client,
        )
        resp = asyncio.run(
            agent.run_turn(uid=uid, bearer_token=token, message="Find dosa near me")
        )
        assert resp.degraded is True
        assert "rate limit" in resp.reply.lower()
        assert "fake-key-for-mock-test" not in resp.reply

    _run_with_server(tmp_path, _body)


def test_mocked_agent_sse_stream_endpoint(tmp_path: Path):
    script = [
        [_ev_created("s1"), *_ev_fc("c1", "view_cart", {})],
        [_ev_created("s2"), *_ev_text("Your cart is empty right now.")],
    ]
    fake_client = FakeGeminiClient(script)

    def _body(app, base, token):
        app.state.agent = TwiggyGenieAgent(
            app.state.settings,
            app.state.auth_service,
            app.state.commerce_service,
            app.state.conversation_service,
            client=fake_client,
        )
        with httpx.Client(timeout=15.0) as client:
            r = client.post(
                f"{base}/api/chat/stream",
                headers={"Authorization": f"Bearer {token}"},
                json={"message": "What is in my cart?"},
            )
            assert r.status_code == 200
            assert "text/event-stream" in r.headers["content-type"]
            body = r.text
            for ev in ("event: meta", "event: tool_call", "event: tool_result", "event: delta", "event: done"):
                assert ev in body
            assert "Your cart is empty right now." in body

    _run_with_server(tmp_path, _body)
