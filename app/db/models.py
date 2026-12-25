"""SQLAlchemy 2.0 ORM models for Twiggy Genie (PostgreSQL + SQLite compatible)."""

from __future__ import annotations

from sqlalchemy import (
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Shared declarative base for ORM models and Alembic migrations."""


class Account(Base):
    """Registered user account with persistent profile and cart."""

    __tablename__ = "accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    profile_json: Mapped[str] = mapped_column(Text, nullable=False)
    cart_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
    updated_at: Mapped[float] = mapped_column(Float, nullable=False)


class UserSession(Base):
    """Bearer token session (SHA-256 digest only). Linked to Account when logged in."""

    __tablename__ = "users"

    uid: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    profile: Mapped[str] = mapped_column(Text, nullable=False)
    cart: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    expires_at: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    revoked: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class OrderRecord(Base):
    """Immutable placed order record scoped by session uid and optional account_id."""

    __tablename__ = "orders"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    uid: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    account_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("accounts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    cart: Mapped[str] = mapped_column(Text, nullable=False)
    created: Mapped[float] = mapped_column(Float, nullable=False)
    cancelled: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("idx_orders_uid_created", "uid", "created"),
        Index("idx_orders_account_created", "account_id", "created"),
    )


class Conversation(Base):
    """Persistent multi-turn conversation owned by one account or eval session."""

    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="New order")
    last_interaction_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
    updated_at: Mapped[float] = mapped_column(Float, nullable=False)


class ConversationMessage(Base):
    """Ordered turn messages and readable tool-call traces for a conversation."""

    __tablename__ = "conversation_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    tool_trace_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
