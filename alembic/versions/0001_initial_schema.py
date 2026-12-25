"""Initial non-destructive schema for accounts, sessions, orders, and conversations.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _table_names() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _column_names(table: str) -> set[str]:
    return {col["name"] for col in sa.inspect(op.get_bind()).get_columns(table)}


def _index_names(table: str) -> set[str]:
    return {idx["name"] for idx in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    tables = _table_names()

    if "accounts" not in tables:
        op.create_table(
            "accounts",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("email", sa.String(length=255), nullable=False),
            sa.Column("password_hash", sa.String(length=255), nullable=False),
            sa.Column("display_name", sa.String(length=100), nullable=False, server_default=""),
            sa.Column("profile_json", sa.Text(), nullable=False),
            sa.Column("cart_json", sa.Text(), nullable=False),
            sa.Column("created_at", sa.Float(), nullable=False),
            sa.Column("updated_at", sa.Float(), nullable=False),
        )
        op.create_index("ix_accounts_email", "accounts", ["email"], unique=True)

    if "users" not in tables:
        op.create_table(
            "users",
            sa.Column("uid", sa.String(length=64), primary_key=True),
            sa.Column(
                "account_id",
                sa.String(length=36),
                sa.ForeignKey("accounts.id", ondelete="CASCADE"),
                nullable=True,
            ),
            sa.Column("profile", sa.Text(), nullable=False),
            sa.Column("cart", sa.Text(), nullable=False),
            sa.Column("created_at", sa.Float(), nullable=False, server_default="0"),
            sa.Column("expires_at", sa.Float(), nullable=False, server_default="0"),
            sa.Column("revoked", sa.Integer(), nullable=False, server_default="0"),
        )
        op.create_index("ix_users_account_id", "users", ["account_id"], unique=False)
    else:
        user_cols = _column_names("users")
        with op.batch_alter_table("users") as batch_op:
            if "account_id" not in user_cols:
                batch_op.add_column(sa.Column("account_id", sa.String(length=36), nullable=True))
            if "created_at" not in user_cols:
                batch_op.add_column(
                    sa.Column("created_at", sa.Float(), nullable=False, server_default="0")
                )
            if "expires_at" not in user_cols:
                batch_op.add_column(
                    sa.Column("expires_at", sa.Float(), nullable=False, server_default="0")
                )
            if "revoked" not in user_cols:
                batch_op.add_column(
                    sa.Column("revoked", sa.Integer(), nullable=False, server_default="0")
                )
        if "ix_users_account_id" not in _index_names("users"):
            op.create_index("ix_users_account_id", "users", ["account_id"], unique=False)

    if "orders" not in tables:
        op.create_table(
            "orders",
            sa.Column("id", sa.String(length=64), primary_key=True),
            sa.Column("uid", sa.String(length=64), nullable=False),
            sa.Column(
                "account_id",
                sa.String(length=36),
                sa.ForeignKey("accounts.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("cart", sa.Text(), nullable=False),
            sa.Column("created", sa.Float(), nullable=False),
            sa.Column("cancelled", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("snapshot", sa.Text(), nullable=True),
        )
        op.create_index("ix_orders_uid", "orders", ["uid"], unique=False)
        op.create_index("ix_orders_account_id", "orders", ["account_id"], unique=False)
        op.create_index("idx_orders_uid_created", "orders", ["uid", "created"], unique=False)
        op.create_index(
            "idx_orders_account_created", "orders", ["account_id", "created"], unique=False
        )
    else:
        order_cols = _column_names("orders")
        with op.batch_alter_table("orders") as batch_op:
            if "account_id" not in order_cols:
                batch_op.add_column(sa.Column("account_id", sa.String(length=36), nullable=True))
            if "snapshot" not in order_cols:
                batch_op.add_column(sa.Column("snapshot", sa.Text(), nullable=True))
        order_indexes = _index_names("orders")
        if "ix_orders_uid" not in order_indexes:
            op.create_index("ix_orders_uid", "orders", ["uid"], unique=False)
        if "ix_orders_account_id" not in order_indexes:
            op.create_index("ix_orders_account_id", "orders", ["account_id"], unique=False)
        if "idx_orders_uid_created" not in order_indexes:
            op.create_index("idx_orders_uid_created", "orders", ["uid", "created"], unique=False)
        if "idx_orders_account_created" not in order_indexes:
            op.create_index(
                "idx_orders_account_created", "orders", ["account_id", "created"], unique=False
            )

    if "conversations" not in tables:
        op.create_table(
            "conversations",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("owner_key", sa.String(length=128), nullable=False),
            sa.Column("title", sa.String(length=200), nullable=False, server_default="New order"),
            sa.Column("last_interaction_id", sa.String(length=255), nullable=True),
            sa.Column("created_at", sa.Float(), nullable=False),
            sa.Column("updated_at", sa.Float(), nullable=False),
        )
        op.create_index(
            "ix_conversations_owner_key", "conversations", ["owner_key"], unique=False
        )

    if "conversation_messages" not in tables:
        op.create_table(
            "conversation_messages",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "conversation_id",
                sa.String(length=36),
                sa.ForeignKey("conversations.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("role", sa.String(length=20), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("tool_trace_json", sa.Text(), nullable=True),
            sa.Column("created_at", sa.Float(), nullable=False),
        )
        op.create_index(
            "ix_conversation_messages_conversation_id",
            "conversation_messages",
            ["conversation_id"],
            unique=False,
        )


def downgrade() -> None:
    # Intentionally conservative: drop only tables introduced in Phase 2B.
    tables = _table_names()
    if "conversation_messages" in tables:
        op.drop_table("conversation_messages")
    if "conversations" in tables:
        op.drop_table("conversations")
