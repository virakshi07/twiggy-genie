"""Authentication and session token lifecycle backed by SQLite."""

from __future__ import annotations

import time

from app.core.config import Settings
from app.core.database import DatabaseManager
from app.core.exceptions import UnauthorizedError
from app.core.security import digest_token, generate_token
from app.models.schemas import Cart, Profile
from app.services.guardrails import validate_profile_location


def empty_cart_payload() -> dict:
    """Default stored cart JSON including server-side approval fields."""
    base = Cart(
        items={},
        total=0,
        over_budget=False,
        extra_confirmation=False,
    ).model_dump()
    base.update(
        {
            "server_approved": False,
            "server_budget_approved": False,
            "server_extra_confirmed": False,
        }
    )
    return base


class AuthService:
    """Issues, validates, and revokes bearer tokens (storing SHA-256 digests only)."""

    def __init__(self, db: DatabaseManager, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def issue_eval_token(self, profile: Profile) -> str:
        """Validate profile location, create a user session row, and return raw bearer token."""
        import json

        validate_profile_location(profile, max_distance_km=self.settings.max_delivery_distance_km)
        token = generate_token(32)
        uid = digest_token(token)
        now = time.time()
        expires_at = now + self.settings.token_ttl_seconds
        cart_json = json.dumps(empty_cart_payload())
        with self.db.write_transaction() as conn:
            conn.execute(
                "INSERT INTO users(uid, profile, cart, created_at, expires_at, revoked) VALUES(?,?,?,?,?,0)",
                (uid, profile.model_dump_json(), cart_json, now, expires_at),
            )
        return token

    def authenticate(self, token: str) -> str:
        """Verify token digest exists, is not revoked, and has not expired."""
        if not token or not token.strip():
            raise UnauthorizedError("Invalid bearer token")
        uid = digest_token(token.strip())
        now = time.time()
        with self.db.read_connection() as conn:
            row = conn.execute(
                "SELECT expires_at, revoked FROM users WHERE uid=?", (uid,)
            ).fetchone()
        if not row:
            raise UnauthorizedError("Invalid bearer token")
        expires_at, revoked = row
        if revoked:
            raise UnauthorizedError("Token has been revoked")
        # expires_at == 0 permits legacy Phase 1 rows migrated before TTL existed.
        if expires_at and expires_at <= now:
            raise UnauthorizedError("Token has expired")
        return uid

    def revoke_token(self, uid: str) -> None:
        """Mark a session token as revoked."""
        with self.db.write_transaction() as conn:
            conn.execute("UPDATE users SET revoked=1 WHERE uid=?", (uid,))

    def get_profile(self, uid: str) -> Profile:
        """Fetch the authenticated user's profile."""
        with self.db.read_connection() as conn:
            row = conn.execute("SELECT profile FROM users WHERE uid=?", (uid,)).fetchone()
        if not row:
            raise UnauthorizedError("Invalid bearer token")
        return Profile.model_validate_json(row[0])
