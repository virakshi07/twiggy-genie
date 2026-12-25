"""Gemini Interactions API agent orchestrating real MCP Streamable HTTP tools."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from google import genai

from app.agent.mcp_client import (
    BLOCKED_AGENT_TOOLS,
    open_mcp_session,
    summarize_tool_result,
)
from app.agent.prompts import build_system_instruction
from app.core.config import Settings
from app.models.schemas import (
    ChatResponse,
    PendingConfirmation,
    Profile,
    ToolTraceEntry,
)
from app.services.auth_service import AuthService
from app.services.commerce_service import CommerceService
from app.services.conversation_service import ConversationService

logger = logging.getLogger(__name__)


def _unwrap_exception(exc: BaseException) -> BaseException:
    """Unwrap anyio/TaskGroup ExceptionGroup wrappers to inspect the real root error."""
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    return exc


def _classify_gemini_error(exc: BaseException) -> str:
    """Convert raw Gemini SDK/network errors into safe, user-friendly messages."""
    root = _unwrap_exception(exc)
    msg = str(root).lower()
    if "429" in msg or "resource_exhausted" in msg or "rate limit" in msg or "quota" in msg:
        return (
            "Gemini free-tier rate limit reached right now. "
            "Please wait a few seconds and try again — your cart and conversation are saved."
        )
    if "401" in msg or "403" in msg or "api_key" in msg or "api key" in msg:
        return "Gemini API authentication failed. Please check GEMINI_API_KEY configuration."
    if "timeout" in msg or "timed out" in msg or "deadline" in msg:
        return "The AI assistant timed out while responding. Please retry in a moment."
    if "not found" in msg or "404" in msg:
        return "The configured Gemini model is unavailable. Check GEMINI_MODEL in .env."
    return "The AI assistant is temporarily unavailable. Please try again shortly."


def _extract_pending_confirmation(
    commerce: CommerceService, uid: str
) -> PendingConfirmation | None:
    """Check DB cart state directly to surface any active preview awaiting human approval."""
    try:
        cart = commerce.view_cart(uid)
    except Exception:
        return None
    if not cart.confirmation_id or not cart.expires_at or not cart.items:
        return None
    restaurant_name = None
    first_dish_id = next(iter(cart.items), None)
    if first_dish_id and first_dish_id in commerce.catalog.dishes:
        rid = commerce.catalog.dishes[first_dish_id]["restaurant_id"]
        restaurant_name = commerce.catalog.restaurants[rid]["name"]
    return PendingConfirmation(
        confirmation_id=cart.confirmation_id,
        total=cart.total,
        over_budget=cart.over_budget,
        extra_confirmation=cart.extra_confirmation,
        expires_at=cart.expires_at,
        items=cart.items,
        restaurant_name=restaurant_name,
    )


def _format_tool_payload(payload: Any) -> dict[str, Any]:
    """Wrap tool output into the Gemini Interactions function_result structure."""
    if isinstance(payload, dict):
        text = json.dumps(payload, ensure_ascii=False)
    else:
        text = str(payload)
    return {"content": [{"type": "text", "text": text}]}


class TwiggyGenieAgent:
    """Multi-turn conversational ordering agent backed by Gemini + real MCP tools."""

    def __init__(
        self,
        settings: Settings,
        auth_service: AuthService,
        commerce_service: CommerceService,
        conversation_service: ConversationService,
        *,
        client: genai.Client | None = None,
    ) -> None:
        self.settings = settings
        self.auth_service = auth_service
        self.commerce_service = commerce_service
        self.conversation_service = conversation_service
        self._client = client

    def _get_client(self) -> genai.Client:
        if self._client is not None:
            return self._client
        if not self.settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured")
        timeout_ms = max(5_000, self.settings.gemini_timeout_seconds * 1000)
        self._client = genai.Client(
            api_key=self.settings.gemini_api_key,
            http_options={"timeout": timeout_ms},
        )
        return self._client

    def _models_to_try(self) -> list[str]:
        models = [self.settings.gemini_model]
        if (
            self.settings.gemini_fallback_model
            and self.settings.gemini_fallback_model != self.settings.gemini_model
        ):
            models.append(self.settings.gemini_fallback_model)
        return models

    def _create_interaction(
        self,
        *,
        model: str,
        user_input: Any,
        tools: list[dict[str, Any]],
        system_instruction: str,
        previous_interaction_id: str | None,
        stream: bool = False,
    ):
        client = self._get_client()
        kwargs: dict[str, Any] = {
            "model": model,
            "input": user_input,
            "tools": tools,
            "system_instruction": system_instruction,
            "stream": stream,
        }
        if previous_interaction_id:
            kwargs["previous_interaction_id"] = previous_interaction_id
        return client.interactions.create(**kwargs)

    async def verify_connectivity(self) -> dict[str, Any]:
        """Lightweight live connectivity probe against the configured Gemini model."""
        if not self.settings.gemini_api_key:
            return {"ok": False, "model": self.settings.gemini_model, "error": "Missing GEMINI_API_KEY"}
        try:
            def _probe():
                client = self._get_client()
                return client.interactions.create(
                    model=self.settings.gemini_model,
                    input="Reply with exactly: OK",
                )

            interaction = await asyncio.to_thread(_probe)
            return {
                "ok": True,
                "model": self.settings.gemini_model,
                "reply": (interaction.output_text or "").strip(),
            }
        except Exception as exc:
            return {
                "ok": False,
                "model": self.settings.gemini_model,
                "error": _classify_gemini_error(exc),
            }

    async def stream_turn(
        self,
        *,
        uid: str,
        bearer_token: str,
        message: str,
        conversation_id: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Run one conversational turn, yielding streaming text, tool traces, and confirmations."""
        owner_key = self.auth_service.get_owner_key(uid)
        profile: Profile = self.auth_service.get_profile(uid)
        conv = self.conversation_service.get_or_create(
            owner_key, conversation_id=conversation_id, title=message[:60]
        )
        self.conversation_service.append_message(owner_key, conv.id, "user", message)

        system_instruction = build_system_instruction(profile)
        tool_trace: list[ToolTraceEntry] = []
        active_model = self.settings.gemini_model
        prev_id = conv.last_interaction_id
        final_reply_chunks: list[str] = []

        yield {"type": "meta", "conversation_id": conv.id, "model": active_model}

        if not self.settings.gemini_api_key and self._client is None:
            fallback = (
                "Gemini API key is not configured. Please set GEMINI_API_KEY in your .env file "
                "or use the REST/MCP commerce endpoints directly."
            )
            self.conversation_service.append_message(owner_key, conv.id, "assistant", fallback)
            yield {"type": "error", "message": fallback}
            yield {
                "type": "done",
                "conversation_id": conv.id,
                "reply": fallback,
                "tool_trace": [],
                "pending_confirmation": None,
                "model": active_model,
                "degraded": True,
            }
            return

        try:
            async with open_mcp_session(self.settings.mcp_base_url, bearer_token) as mcp_client:
                tools = await mcp_client.list_gemini_tools()
                next_input: Any = message
                last_interaction_id = prev_id

                for _step in range(self.settings.agent_max_tool_steps + 1):
                    interaction_id: str | None = None
                    function_calls: dict[int, dict[str, Any]] = {}
                    step_text_parts: list[str] = []

                    # Pick primary model (or configured fallback on failure before tool output).
                    stream_events = None
                    last_exc: Exception | None = None
                    for candidate_model in self._models_to_try():
                        try:
                            active_model = candidate_model
                            stream_events = await asyncio.to_thread(
                                lambda m=candidate_model, inp=next_input, pid=last_interaction_id: list(
                                    self._create_interaction(
                                        model=m,
                                        user_input=inp,
                                        tools=tools,
                                        system_instruction=system_instruction,
                                        previous_interaction_id=pid,
                                        stream=True,
                                    )
                                )
                            )
                            break
                        except Exception as exc:
                            last_exc = exc
                            logger.warning("Gemini model %s failed: %s", candidate_model, type(exc).__name__)
                    if stream_events is None:
                        raise last_exc or RuntimeError("Gemini request failed")

                    current_fc_idx: int | None = None
                    for event in stream_events:
                        etype = getattr(event, "event_type", "")
                        if etype == "interaction.created":
                            inter = getattr(event, "interaction", None)
                            if inter is not None and getattr(inter, "id", None):
                                interaction_id = inter.id
                        elif etype == "step.start":
                            step = getattr(event, "step", None)
                            if step is not None and getattr(step, "type", "") == "function_call":
                                idx = getattr(event, "index", len(function_calls))
                                current_fc_idx = idx
                                function_calls[idx] = {
                                    "id": getattr(step, "id", ""),
                                    "name": getattr(step, "name", ""),
                                    "arguments_obj": getattr(step, "arguments", None),
                                    "arguments_buf": "",
                                }
                        elif etype == "step.delta":
                            delta = getattr(event, "delta", None)
                            dtype = getattr(delta, "type", "")
                            if dtype == "text":
                                chunk = getattr(delta, "text", "") or ""
                                if chunk:
                                    step_text_parts.append(chunk)
                                    final_reply_chunks.append(chunk)
                                    yield {"type": "delta", "text": chunk}
                            elif dtype == "arguments_delta" and current_fc_idx is not None:
                                function_calls[current_fc_idx]["arguments_buf"] += (
                                    getattr(delta, "arguments", "") or ""
                                )
                            elif dtype == "function_call" and current_fc_idx is not None:
                                # Fallback if SDK sends full function_call delta object.
                                d_args = getattr(delta, "arguments", None)
                                if isinstance(d_args, dict) and d_args:
                                    function_calls[current_fc_idx]["arguments_obj"] = d_args
                                elif isinstance(d_args, str):
                                    function_calls[current_fc_idx]["arguments_buf"] += d_args
                        elif etype == "step.stop":
                            step_obj = getattr(event, "step", None)
                            if (
                                step_obj is not None
                                and getattr(step_obj, "type", "") == "function_call"
                                and current_fc_idx is not None
                                and isinstance(getattr(step_obj, "arguments", None), dict)
                                and step_obj.arguments
                            ):
                                function_calls[current_fc_idx]["arguments_obj"] = step_obj.arguments
                            current_fc_idx = None

                    if interaction_id:
                        last_interaction_id = interaction_id

                    if not function_calls:
                        break

                    # Execute all requested MCP tool calls in order.
                    result_inputs: list[dict[str, Any]] = []
                    for _idx in sorted(function_calls):
                        fc = function_calls[_idx]
                        name = fc["name"]
                        if isinstance(fc["arguments_obj"], dict) and fc["arguments_obj"]:
                            args = fc["arguments_obj"]
                        elif fc["arguments_buf"].strip():
                            try:
                                args = json.loads(fc["arguments_buf"])
                            except json.JSONDecodeError:
                                args = {}
                        elif isinstance(fc["arguments_obj"], dict):
                            args = fc["arguments_obj"]
                        else:
                            args = {}

                        yield {"type": "tool_call", "tool": name, "arguments": args}

                        if name in BLOCKED_AGENT_TOOLS:
                            payload: Any = (
                                "Order placement is blocked for the AI agent. "
                                "Show the preview and ask the user to confirm manually."
                            )
                            is_error = True
                        else:
                            payload, is_error = await mcp_client.call_tool(name, args)

                        summary = summarize_tool_result(name, payload, is_error)
                        entry = ToolTraceEntry(
                            tool=name,
                            arguments=args,
                            is_error=is_error,
                            summary=summary,
                        )
                        tool_trace.append(entry)
                        yield {"type": "tool_result", **entry.model_dump()}

                        result_inputs.append(
                            {
                                "type": "function_result",
                                "name": name,
                                "call_id": fc["id"],
                                "result": _format_tool_payload(payload),
                            }
                        )

                    next_input = result_inputs

                reply = "".join(final_reply_chunks).strip()
                if not reply:
                    reply = "I've updated your request. Please check your cart preview to continue."
                    yield {"type": "delta", "text": reply}

                pending = _extract_pending_confirmation(self.commerce_service, uid)
                if pending is not None:
                    yield {"type": "confirmation", "pending_confirmation": pending.model_dump()}

                self.conversation_service.append_message(
                    owner_key,
                    conv.id,
                    "assistant",
                    reply,
                    tool_trace=tool_trace,
                    last_interaction_id=last_interaction_id,
                )
                yield {
                    "type": "done",
                    "conversation_id": conv.id,
                    "reply": reply,
                    "tool_trace": [t.model_dump() for t in tool_trace],
                    "pending_confirmation": pending.model_dump() if pending else None,
                    "model": active_model,
                    "degraded": False,
                }
        except Exception as exc:
            friendly = _classify_gemini_error(exc)
            logger.warning("Agent turn degraded: %s", type(exc).__name__)
            pending = _extract_pending_confirmation(self.commerce_service, uid)
            self.conversation_service.append_message(
                owner_key,
                conv.id,
                "assistant",
                friendly,
                tool_trace=tool_trace,
            )
            yield {"type": "error", "message": friendly}
            yield {
                "type": "done",
                "conversation_id": conv.id,
                "reply": friendly,
                "tool_trace": [t.model_dump() for t in tool_trace],
                "pending_confirmation": pending.model_dump() if pending else None,
                "model": active_model,
                "degraded": True,
            }

    async def run_turn(
        self,
        *,
        uid: str,
        bearer_token: str,
        message: str,
        conversation_id: str | None = None,
    ) -> ChatResponse:
        """Non-streaming wrapper returning the final ChatResponse."""
        final: dict[str, Any] | None = None
        async for event in self.stream_turn(
            uid=uid,
            bearer_token=bearer_token,
            message=message,
            conversation_id=conversation_id,
        ):
            if event.get("type") == "done":
                final = event
        if final is None:
            raise RuntimeError("Agent turn ended without done event")
        return ChatResponse(
            conversation_id=final["conversation_id"],
            reply=final["reply"],
            tool_trace=[ToolTraceEntry(**t) for t in final["tool_trace"]],
            pending_confirmation=(
                PendingConfirmation(**final["pending_confirmation"])
                if final["pending_confirmation"]
                else None
            ),
            model=final["model"],
            degraded=bool(final["degraded"]),
        )
