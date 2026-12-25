"""Real MCP Streamable HTTP client used by the Gemini agent."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from mcp import ClientSession

try:
    from mcp.client.streamable_http import streamable_http_client
except ImportError:  # pragma: no cover - fallback for older mcp versions
    from mcp.client.streamable_http import streamablehttp_client as streamable_http_client  # type: ignore[assignment]

# Defense-in-depth: the LLM is never allowed to invoke place_order directly.
BLOCKED_AGENT_TOOLS = frozenset({"place_order"})


def _clean_schema_for_gemini(schema: dict[str, Any] | None) -> dict[str, Any]:
    """Keep standard JSON Schema keys accepted by Gemini function declarations."""
    if not schema:
        return {"type": "object", "properties": {}}
    allowed = {"type", "properties", "required", "description", "enum", "items", "default"}
    cleaned: dict[str, Any] = {}
    for key, val in schema.items():
        if key == "anyOf" and isinstance(val, list):
            non_null = [v for v in val if isinstance(v, dict) and v.get("type") != "null"]
            if len(non_null) == 1:
                cleaned.update(_clean_schema_for_gemini(non_null[0]))
            continue
        if key not in allowed:
            continue
        if key == "properties" and isinstance(val, dict):
            cleaned[key] = {
                pname: _clean_schema_for_gemini(pschema) if isinstance(pschema, dict) else pschema
                for pname, pschema in val.items()
            }
        elif key == "items" and isinstance(val, dict):
            cleaned[key] = _clean_schema_for_gemini(val)
        else:
            cleaned[key] = val
    if "type" not in cleaned:
        cleaned["type"] = "object"
    return cleaned


def summarize_tool_result(tool_name: str, payload: Any, is_error: bool) -> str:
    """Produce a short, human-readable summary for tool-call traces."""
    if is_error:
        text = str(payload).strip()
        return f"Blocked/error: {text[:140]}"
    if isinstance(payload, dict):
        if "result" in payload and isinstance(payload["result"], list):
            count = len(payload["result"])
            if tool_name == "search_restaurants":
                return f"Found {count} matching restaurant(s)"
            if tool_name == "get_menu":
                return f"Loaded {count} safe dish(es)"
            return f"Returned {count} item(s)"
        if tool_name in {"add_to_cart", "view_cart", "preview_order"}:
            total = payload.get("total", 0)
            items = payload.get("items", {})
            qty = sum(items.values()) if isinstance(items, dict) else 0
            extra = " (preview ready — awaiting confirmation)" if payload.get("confirmation_id") else ""
            if payload.get("extra_confirmation"):
                extra += " [>₹2000 extra confirm]"
            elif payload.get("over_budget"):
                extra += " [over budget]"
            return f"Cart: {qty} item(s), ₹{total}{extra}"
        if tool_name in {"track_order", "cancel_order"}:
            return f"Order {payload.get('order_id', '')}: {payload.get('status', 'UNKNOWN')}"
    return "OK"


@asynccontextmanager
async def open_mcp_session(
    base_url: str, bearer_token: str, *, timeout: float = 15.0
) -> AsyncIterator["MCPToolClient"]:
    """Connect to the live `/mcp` Streamable HTTP endpoint using the user's Bearer token."""
    url = f"{base_url.rstrip('/')}/mcp"
    headers = {"Authorization": f"Bearer {bearer_token}"}
    async with httpx.AsyncClient(headers=headers, timeout=timeout) as http_client:
        async with streamable_http_client(url, http_client=http_client) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield MCPToolClient(session)


class MCPToolClient:
    """Thin adapter exposing `/mcp` tools to Gemini while withholding `place_order`."""

    def __init__(self, session: ClientSession) -> None:
        self._session = session

    async def list_gemini_tools(self) -> list[dict[str, Any]]:
        """Discover MCP tools dynamically and convert them to Gemini Interactions tool schemas."""
        tools_response = await self._session.list_tools()
        declarations: list[dict[str, Any]] = []
        for tool in tools_response.tools:
            if tool.name in BLOCKED_AGENT_TOOLS:
                continue
            declarations.append(
                {
                    "type": "function",
                    "name": tool.name,
                    "description": tool.description or f"Call {tool.name}",
                    "parameters": _clean_schema_for_gemini(tool.inputSchema),
                }
            )
        return declarations

    async def call_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> tuple[dict[str, Any] | str, bool]:
        """Execute an allowed MCP tool on the server; hard-block `place_order`."""
        if name in BLOCKED_AGENT_TOOLS:
            return (
                "Order placement cannot be executed by the AI agent. "
                "Ask the human user to confirm the preview using the confirmation button.",
                True,
            )
        result = await self._session.call_tool(name, arguments or {})
        is_error = bool(result.isError)
        if not is_error and result.structuredContent is not None:
            return result.structuredContent, False
        text_parts = [
            getattr(block, "text", str(block)) for block in (result.content or [])
        ]
        joined = "\n".join(text_parts).strip()
        if not is_error and joined:
            try:
                return json.loads(joined), False
            except json.JSONDecodeError:
                return joined, False
        return joined or ("Tool error" if is_error else "OK"), is_error
