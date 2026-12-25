"""SQLAlchemy 2.0 database manager supporting both Supabase PostgreSQL and local SQLite."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import normalize_database_url
from app.db.models import Base


class DatabaseManager:
    """Manages SQLAlchemy 2.0 engines and sessions across PostgreSQL and SQLite."""

    def __init__(self, db_path: str = "twiggy.db", *, database_url: str = "") -> None:
        self.db_path = db_path
        if database_url and database_url.strip():
            self.database_url = normalize_database_url(database_url)
        else:
            self.database_url = f"sqlite:///{db_path}"

        self.is_sqlite = self.database_url.startswith("sqlite")
        self.is_postgres = self.database_url.startswith("postgresql")

        engine_kwargs: dict = {
            "future": True,
            "pool_pre_ping": True,
        }
        if self.is_sqlite:
            engine_kwargs["connect_args"] = {
                "check_same_thread": False,
                "timeout": 5.0,
            }
        else:
            # Conservative pool size and fast fail connect timeout for Supabase / Postgres.
            engine_kwargs["connect_args"] = {"connect_timeout": 10}
            engine_kwargs["pool_size"] = 5
            engine_kwargs["max_overflow"] = 5
            engine_kwargs["pool_recycle"] = 1800

        self.engine: Engine = create_engine(self.database_url, **engine_kwargs)

        if self.is_sqlite:
            @event.listens_for(self.engine, "connect")
            def _configure_sqlite(dbapi_conn, _connection_record) -> None:
                if isinstance(dbapi_conn, sqlite3.Connection):
                    cursor = dbapi_conn.cursor()
                    cursor.execute("PRAGMA busy_timeout=5000")
                    cursor.execute("PRAGMA foreign_keys=ON")
                    cursor.close()

        self._session_factory = sessionmaker(
            bind=self.engine,
            expire_on_commit=False,
            autoflush=False,
            future=True,
        )

    def init_db(self) -> None:
        """Create missing tables and idempotently upgrade legacy Phase 1/2A schemas."""
        if self.is_sqlite:
            with self.engine.connect() as conn:
                conn.execute(text("PRAGMA journal_mode=WAL"))
                conn.commit()

        Base.metadata.create_all(self.engine)

        # Non-destructive column upgrades for any pre-existing legacy SQLite or Postgres tables.
        with self.engine.begin() as conn:
            insp = inspect(conn)
            tables = set(insp.get_table_names())
            if "users" in tables:
                user_cols = {c["name"] for c in insp.get_columns("users")}
                if "account_id" not in user_cols:
                    conn.execute(text("ALTER TABLE users ADD COLUMN account_id VARCHAR(36)"))
                if "created_at" not in user_cols:
                    conn.execute(text("ALTER TABLE users ADD COLUMN created_at FLOAT NOT NULL DEFAULT 0"))
                if "expires_at" not in user_cols:
                    conn.execute(text("ALTER TABLE users ADD COLUMN expires_at FLOAT NOT NULL DEFAULT 0"))
                if "revoked" not in user_cols:
                    conn.execute(text("ALTER TABLE users ADD COLUMN revoked INTEGER NOT NULL DEFAULT 0"))
                conn.execute(
                    text("CREATE INDEX IF NOT EXISTS ix_users_account_id ON users (account_id)")
                )

            if "orders" in tables:
                order_cols = {c["name"] for c in insp.get_columns("orders")}
                if "account_id" not in order_cols:
                    conn.execute(text("ALTER TABLE orders ADD COLUMN account_id VARCHAR(36)"))
                if "snapshot" not in order_cols:
                    conn.execute(text("ALTER TABLE orders ADD COLUMN snapshot TEXT"))
                conn.execute(
                    text("CREATE INDEX IF NOT EXISTS ix_orders_uid ON orders (uid)")
                )
                conn.execute(
                    text("CREATE INDEX IF NOT EXISTS ix_orders_account_id ON orders (account_id)")
                )
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS idx_orders_uid_created ON orders (uid, created)"
                    )
                )
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS idx_orders_account_created ON orders (account_id, created)"
                    )
                )

    def ping(self) -> bool:
        """Verify live DB connectivity without exposing credentials."""
        with self.engine.connect() as conn:
            return conn.execute(text("SELECT 1")).scalar() == 1

    @contextmanager
    def read_session(self) -> Iterator[Session]:
        """Open a read-only session (no write lock acquired on SQLite WAL)."""
        session = self._session_factory()
        try:
            yield session
        finally:
            session.close()

    @contextmanager
    def write_session(self) -> Iterator[Session]:
        """Open an atomic write transaction (BEGIN IMMEDIATE on SQLite, FOR UPDATE compatible on PG)."""
        session = self._session_factory()
        try:
            if self.is_sqlite:
                # Force an immediate RESERVED write lock on SQLite to prevent concurrent checkout races.
                conn = session.connection()
                raw_conn = conn.connection.driver_connection
                if isinstance(raw_conn, sqlite3.Connection) and not raw_conn.in_transaction:
                    raw_conn.execute("BEGIN IMMEDIATE")
                else:
                    conn.execute(text("BEGIN IMMEDIATE"))
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def dispose(self) -> None:
        """Dispose pooled connections cleanly."""
        self.engine.dispose()
