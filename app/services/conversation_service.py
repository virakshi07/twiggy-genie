"""Persistent multi-turn conversation storage with strict owner isolation."""

from __future__ import annotations

import json
import time
import uuid

from sqlalchemy import desc, select

from app.core.database import DatabaseManager
from app.core.exceptions import NotFoundError
from app.db.models import Conversation, ConversationMessage
from app.models.schemas import (
    ChatMessageOut,
    ConversationDetail,
    ConversationSummary,
    ToolTraceEntry,
)


class ConversationService:
    """Stores conversations and messages per account or eval session."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def get_or_create(
        self,
        owner_key: str,
        conversation_id: str | None = None,
        *,
        title: str = "New order",
    ) -> Conversation:
        now = time.time()
        with self.db.write_session() as session:
            if conversation_id:
                existing = session.execute(
                    select(Conversation).where(
                        Conversation.id == conversation_id,
                        Conversation.owner_key == owner_key,
                    )
                ).scalar_one_or_none()
                if existing is None:
                    raise NotFoundError("Conversation not found")
                return existing

            clean_title = (title.strip()[:80] or "New order")
            conv = Conversation(
                id=str(uuid.uuid4()),
                owner_key=owner_key,
                title=clean_title,
                last_interaction_id=None,
                created_at=now,
                updated_at=now,
            )
            session.add(conv)
            return conv

    def append_message(
        self,
        owner_key: str,
        conversation_id: str,
        role: str,
        content: str,
        *,
        tool_trace: list[ToolTraceEntry] | None = None,
        last_interaction_id: str | None = None,
    ) -> ChatMessageOut:
        now = time.time()
        msg_id = str(uuid.uuid4())
        trace_list = tool_trace or []
        trace_json = json.dumps([t.model_dump() for t in trace_list]) if trace_list else None
        with self.db.write_session() as session:
            conv = session.execute(
                select(Conversation).where(
                    Conversation.id == conversation_id,
                    Conversation.owner_key == owner_key,
                )
            ).scalar_one_or_none()
            if conv is None:
                raise NotFoundError("Conversation not found")
            conv.updated_at = now
            if last_interaction_id:
                conv.last_interaction_id = last_interaction_id
            session.add(
                ConversationMessage(
                    id=msg_id,
                    conversation_id=conversation_id,
                    role=role,
                    content=content,
                    tool_trace_json=trace_json,
                    created_at=now,
                )
            )
        return ChatMessageOut(
            id=msg_id,
            role=role,
            content=content,
            tool_trace=trace_list,
            created_at=now,
        )

    def list_conversations(self, owner_key: str) -> list[ConversationSummary]:
        with self.db.read_session() as session:
            rows = (
                session.execute(
                    select(Conversation)
                    .where(Conversation.owner_key == owner_key)
                    .order_by(desc(Conversation.updated_at))
                )
                .scalars()
                .all()
            )
        return [
            ConversationSummary(
                id=c.id,
                title=c.title,
                created_at=c.created_at,
                updated_at=c.updated_at,
            )
            for c in rows
        ]

    def get_conversation_detail(
        self, owner_key: str, conversation_id: str
    ) -> ConversationDetail:
        with self.db.read_session() as session:
            conv = session.execute(
                select(Conversation).where(
                    Conversation.id == conversation_id,
                    Conversation.owner_key == owner_key,
                )
            ).scalar_one_or_none()
            if conv is None:
                raise NotFoundError("Conversation not found")
            msgs = (
                session.execute(
                    select(ConversationMessage)
                    .where(ConversationMessage.conversation_id == conversation_id)
                    .order_by(ConversationMessage.created_at.asc())
                )
                .scalars()
                .all()
            )
        return ConversationDetail(
            id=conv.id,
            title=conv.title,
            messages=[
                ChatMessageOut(
                    id=m.id,
                    role=m.role,
                    content=m.content,
                    tool_trace=[
                        ToolTraceEntry(**item)
                        for item in (json.loads(m.tool_trace_json) if m.tool_trace_json else [])
                    ],
                    created_at=m.created_at,
                )
                for m in msgs
            ],
        )

    def get_recent_messages(
        self, owner_key: str, conversation_id: str, limit: int = 12
    ) -> list[tuple[str, str]]:
        """Return recent (role, content) pairs for local fallback context when needed."""
        with self.db.read_session() as session:
            conv = session.execute(
                select(Conversation.id).where(
                    Conversation.id == conversation_id,
                    Conversation.owner_key == owner_key,
                )
            ).scalar_one_or_none()
            if conv is None:
                raise NotFoundError("Conversation not found")
            rows = (
                session.execute(
                    select(ConversationMessage.role, ConversationMessage.content)
                    .where(ConversationMessage.conversation_id == conversation_id)
                    .order_by(desc(ConversationMessage.created_at))
                    .limit(limit)
                )
                .all()
            )
        return list(reversed([(r, c) for r, c in rows]))
