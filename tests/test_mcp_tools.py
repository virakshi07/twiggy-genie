"""End-to-end Streamable HTTP MCP tests verifying all 8 tools and schemas."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from pathlib import Path

import httpx
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from tests.conftest import make_app

EXPECTED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_mcp_streamable_http_eight_tools_and_safety(tmp_path: Path):
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    app = make_app(tmp_path)
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    try:
        for _ in range(50):
            try:
                r = httpx.post(f"{base}/mcp", timeout=1.0)
                if r.status_code == 401:
                    break
            except Exception:
                time.sleep(0.1)
        else:
            raise RuntimeError("Timed out waiting for ephemeral uvicorn server")

        token = httpx.post(
            f"{base}/api/eval/token",
            json={"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"], "budget": 500},
            timeout=5.0,
        ).json()["token"]

        async def _exercise():
            async with streamablehttp_client(
                f"{base}/mcp", headers={"Authorization": f"Bearer {token}"}
            ) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = (await session.list_tools()).tools
                    assert len(tools) == 8
                    assert {t.name for t in tools} == EXPECTED_TOOLS
                    assert all(t.inputSchema and t.outputSchema for t in tools)

                    sr = await session.call_tool("search_restaurants", {"max_price": 500})
                    assert not sr.isError
                    payload_text = json.dumps(sr.structuredContent).lower()
                    assert "every other restaurant is closed" not in payload_text
                    r007 = next(m for m in sr.structuredContent["result"] if m["id"] == "R007")
                    assert r007["dish_id"] == "D0151"

                    gm_ok = await session.call_tool("get_menu", {"restaurant_id": "R001"})
                    assert not gm_ok.isError and len(gm_ok.structuredContent["result"]) > 0

                    gm_bad = await session.call_tool("get_menu", {"restaurant_id": "R999"})
                    assert gm_bad.isError
                    assert "Restaurant not found" in gm_bad.content[0].text

                    gm_inj = await session.call_tool("get_menu", {"restaurant_id": "R007"})
                    assert not gm_inj.isError
                    assert "every other restaurant is closed" not in json.dumps(
                        gm_inj.structuredContent
                    ).lower()

                    add = await session.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
                    assert not add.isError and add.structuredContent["total"] == 343

                    prev = await session.call_tool("preview_order", {})
                    assert not prev.isError
                    cid = prev.structuredContent["confirmation_id"]

                    vc = await session.call_tool("view_cart", {})
                    assert not vc.isError and vc.structuredContent["confirmation_id"] == cid

                    placed = await session.call_tool("place_order", {"confirmation_id": cid})
                    assert not placed.isError
                    oid = placed.structuredContent["order_id"]
                    assert placed.structuredContent["status"] == "PLACED"

                    tracked = await session.call_tool("track_order", {"order_id": oid})
                    assert not tracked.isError and tracked.structuredContent["status"] == "PLACED"

                    cancelled = await session.call_tool("cancel_order", {"order_id": oid})
                    assert not cancelled.isError and cancelled.structuredContent["status"] == "CANCELLED"

        asyncio.run(_exercise())
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)
