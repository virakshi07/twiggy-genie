"""Conversational AI agent routes (JSON + SSE streaming) and conversation history."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app.api.middleware import extract_bearer_token, get_authenticated_uid
from app.models.schemas import (
    ChatRequest,
    ChatResponse,
    ConversationDetail,
    ConversationSummary,
)

router = APIRouter(prefix="/api", tags=["agent"])


@router.get("/agent/health")
def agent_health(request: Request) -> dict[str, object]:
    """Report Gemini agent configuration status without exposing any credentials."""
    settings = request.app.state.settings
    return {
        "configured": bool(settings.gemini_api_key),
        "model": settings.gemini_model,
        "mcp_base_url": settings.mcp_base_url,
    }


@router.post("/chat", response_model=ChatResponse)
async def chat(
    body: ChatRequest,
    request: Request,
    uid: str = Depends(get_authenticated_uid),
) -> ChatResponse:
    """Run one conversational turn against the Gemini + MCP agent."""
    token = extract_bearer_token(request.headers.get("authorization", ""))
    return await request.app.state.agent.run_turn(
        uid=uid,
        bearer_token=token,
        message=body.message,
        conversation_id=body.conversation_id,
    )


@router.post("/chat/stream")
async def chat_stream(
    body: ChatRequest,
    request: Request,
    uid: str = Depends(get_authenticated_uid),
) -> StreamingResponse:
    """Stream SSE events (`meta`, `tool_call`, `tool_result`, `delta`, `confirmation`, `done`)."""
    token = extract_bearer_token(request.headers.get("authorization", ""))

    async def event_generator():
        async for event in request.app.state.agent.stream_turn(
            uid=uid,
            bearer_token=token,
            message=body.message,
            conversation_id=body.conversation_id,
        ):
            event_type = event.get("type", "message")
            yield f"event: {event_type}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/conversations", response_model=list[ConversationSummary])
def list_conversations(
    request: Request, uid: str = Depends(get_authenticated_uid)
) -> list[ConversationSummary]:
    owner_key = request.app.state.auth_service.get_owner_key(uid)
    return request.app.state.conversation_service.list_conversations(owner_key)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(
    conversation_id: str,
    request: Request,
    uid: str = Depends(get_authenticated_uid),
) -> ConversationDetail:
    owner_key = request.app.state.auth_service.get_owner_key(uid)
    return request.app.state.conversation_service.get_conversation_detail(
        owner_key, conversation_id
    )
