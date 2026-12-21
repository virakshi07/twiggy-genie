"""SQLite database manager with WAL mode, separate read/write contexts, and idempotent migration."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager


class DatabaseManager:
    """Manages SQLite connections with concurrency-safe writes and non-blocking reads."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path

    def _connect(self, *, isolation_level: str | None = "") -> sqlite3.Connection:
        conn = sqlite3.connect(
            self.db_path,
            timeout=5.0,
            isolation_level=isolation_level,
        )
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def init_db(self) -> None:
        """Initialize schema, enable WAL mode, and migrate any legacy Phase 1 database."""
        conn = self._connect(isolation_level=None)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    uid TEXT PRIMARY KEY,
                    profile TEXT NOT NULL,
                    cart TEXT NOT NULL,
                    created_at REAL NOT NULL DEFAULT 0,
                    expires_at REAL NOT NULL DEFAULT 0,
                    revoked INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS orders (
                    id TEXT PRIMARY KEY,
                    uid TEXT NOT NULL,
                    cart TEXT NOT NULL,
                    created REAL NOT NULL,
                    cancelled INTEGER NOT NULL DEFAULT 0,
                    snapshot TEXT
                )
                """
            )

            # Idempotent column upgrades for legacy Phase 1 twiggy.db files.
            self._ensure_column(conn, "users", "created_at", "REAL NOT NULL DEFAULT 0")
            self._ensure_column(conn, "users", "expires_at", "REAL NOT NULL DEFAULT 0")
            self._ensure_column(conn, "users", "revoked", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "orders", "snapshot", "TEXT")

            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_orders_uid_created ON orders(uid, created DESC)"
            )
        finally:
            conn.close()

    @staticmethod
    def _ensure_column(
        conn: sqlite3.Connection, table: str, column: str, definition: str
    ) -> None:
        rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
        existing = {row[1] for row in rows}
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    @contextmanager
    def read_connection(self) -> Iterator[sqlite3.Connection]:
        """Open a lightweight read connection without taking a write lock."""
        conn = self._connect(isolation_level=None)
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def write_transaction(self) -> Iterator[sqlite3.Connection]:
        """Execute statements inside an atomic BEGIN IMMEDIATE write transaction."""
        conn = self._connect(isolation_level=None)
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
