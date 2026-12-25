"""Authentication, persistent accounts (Argon2id), and session token lifecycle."""

from __future__ import annotations

import json
import time
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.core.database import DatabaseManager
from app.core.exceptions import ConflictError, UnauthorizedError
from app.core.security import (
    digest_token,
    generate_token,
    hash_password,
    verify_password,
)
from app.db.models import Account, UserSession
from app.models.schemas import (
    AccountInfo,
    AuthResponse,
    Cart,
    LoginRequest,
    Profile,
    SignupRequest,
)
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
    """Handles account signup/login/logout, eval token issuance, and session validation."""

    def __init__(self, db: DatabaseManager, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def _create_session_row(
        self,
        session,
        *,
        profile: Profile,
        account_id: str | None,
        now: float,
    ) -> tuple[str, float]:
        token = generate_token(32)
        uid = digest_token(token)
        expires_at = now + self.settings.token_ttl_seconds
        session.add(
            UserSession(
                uid=uid,
                account_id=account_id,
                profile=profile.model_dump_json(),
                cart=json.dumps(empty_cart_payload()),
                created_at=now,
                expires_at=expires_at,
                revoked=0,
            )
        )
        return token, expires_at

    def signup(self, req: SignupRequest) -> AuthResponse:
        """Create a new persistent account with Argon2id password hash and issue a session token."""
        validate_profile_location(
            req.profile, max_distance_km=self.settings.max_delivery_distance_km
        )
        now = time.time()
        account_id = str(uuid.uuid4())
        pw_hash = hash_password(req.password)
        profile_json = req.profile.model_dump_json()
        cart_json = json.dumps(empty_cart_payload())

        try:
            with self.db.write_session() as session:
                existing = session.execute(
                    select(Account.id).where(Account.email == req.email)
                ).scalar_one_or_none()
                if existing is not None:
                    raise ConflictError("An account with this email already exists")

                account = Account(
                    id=account_id,
                    email=req.email,
                    password_hash=pw_hash,
                    display_name=req.display_name,
                    profile_json=profile_json,
                    cart_json=cart_json,
                    created_at=now,
                    updated_at=now,
                )
                session.add(account)
                session.flush()
                token, expires_at = self._create_session_row(
                    session, profile=req.profile, account_id=account_id, now=now
                )
        except IntegrityError as exc:
            raise ConflictError("An account with this email already exists") from exc

        return AuthResponse(
            token=token,
            expires_at=expires_at,
            account=AccountInfo(
                id=account_id,
                email=req.email,
                display_name=req.display_name,
                profile=req.profile,
                created_at=now,
            ),
        )

    def login(self, req: LoginRequest) -> AuthResponse:
        """Authenticate an account email/password and issue a fresh bearer session token."""
        now = time.time()
        with self.db.write_session() as session:
            account = session.execute(
                select(Account).where(Account.email == req.email)
            ).scalar_one_or_none()
            if account is None or not verify_password(req.password, account.password_hash):
                raise UnauthorizedError("Invalid email or password")

            profile = Profile.model_validate_json(account.profile_json)
            token, expires_at = self._create_session_row(
                session, profile=profile, account_id=account.id, now=now
            )
            info = AccountInfo(
                id=account.id,
                email=account.email,
                display_name=account.display_name,
                profile=profile,
                created_at=account.created_at,
            )

        return AuthResponse(token=token, expires_at=expires_at, account=info)

    def issue_eval_token(self, profile: Profile) -> str:
        """Validate profile location, create an ephemeral session row, and return bearer token."""
        validate_profile_location(
            profile, max_distance_km=self.settings.max_delivery_distance_km
        )
        now = time.time()
        with self.db.write_session() as session:
            token, _ = self._create_session_row(
                session, profile=profile, account_id=None, now=now
            )
        return token

    def authenticate(self, token: str) -> str:
        """Verify token digest exists, is not revoked, and has not expired."""
        if not token or not token.strip():
            raise UnauthorizedError("Invalid bearer token")
        uid = digest_token(token.strip())
        now = time.time()
        with self.db.read_session() as session:
            row = session.execute(
                select(UserSession.expires_at, UserSession.revoked).where(
                    UserSession.uid == uid
                )
            ).one_or_none()
        if row is None:
            raise UnauthorizedError("Invalid bearer token")
        expires_at, revoked = row
        if revoked:
            raise UnauthorizedError("Token has been revoked")
        if expires_at and expires_at <= now:
            raise UnauthorizedError("Token has expired")
        return uid

    def revoke_token(self, uid: str) -> None:
        """Mark a session token as revoked (logout)."""
        with self.db.write_session() as session:
            user_session = session.get(UserSession, uid)
            if user_session is not None:
                user_session.revoked = 1

    def logout(self, uid: str) -> None:
        """Alias for revoking the current bearer session."""
        self.revoke_token(uid)

    def issue_mcp_token(self, uid: str) -> str:
        """Generate a separate 24h bearer token scoped to the same account (or guest profile)."""
        now = time.time()
        with self.db.write_session() as session:
            user_session = session.get(UserSession, uid)
            if user_session is None:
                raise UnauthorizedError("Invalid bearer token")
            account_id = user_session.account_id
            if account_id:
                account = session.get(Account, account_id)
                profile = (
                    Profile.model_validate_json(account.profile_json)
                    if account is not None
                    else Profile.model_validate_json(user_session.profile)
                )
            else:
                profile = Profile.model_validate_json(user_session.profile)
            token, _ = self._create_session_row(
                session, profile=profile, account_id=account_id, now=now
            )
        return token

    def revoke_other_sessions(self, uid: str) -> int:
        """Revoke all other active sessions belonging to the same account."""
        count = 0
        with self.db.write_session() as session:
            user_session = session.get(UserSession, uid)
            if user_session is None:
                raise UnauthorizedError("Invalid bearer token")
            if not user_session.account_id:
                return 0
            others = (
                session.execute(
                    select(UserSession).where(
                        UserSession.account_id == user_session.account_id,
                        UserSession.uid != uid,
                        UserSession.revoked == 0,
                    )
                )
                .scalars()
                .all()
            )
            for other in others:
                other.revoked = 1
                count += 1
        return count

    def get_owner_key(self, uid: str) -> str:
        """Return stable ownership key for conversations (account-scoped or eval-session-scoped)."""
        with self.db.read_session() as session:
            account_id = session.execute(
                select(UserSession.account_id).where(UserSession.uid == uid)
            ).scalar_one_or_none()
        if account_id:
            return f"acct:{account_id}"
        return f"uid:{uid}"

    def get_account_info(self, uid: str) -> AccountInfo | None:
        """Return persistent account metadata if the session belongs to a registered account."""
        with self.db.read_session() as session:
            user_session = session.get(UserSession, uid)
            if user_session is None:
                raise UnauthorizedError("Invalid bearer token")
            if not user_session.account_id:
                return None
            account = session.get(Account, user_session.account_id)
            if account is None:
                return None
            return AccountInfo(
                id=account.id,
                email=account.email,
                display_name=account.display_name,
                profile=Profile.model_validate_json(account.profile_json),
                created_at=account.created_at,
            )

    def get_profile(self, uid: str) -> Profile:
        """Fetch the authenticated user's profile (from Account if logged in, else session)."""
        with self.db.read_session() as session:
            user_session = session.get(UserSession, uid)
            if user_session is None:
                raise UnauthorizedError("Invalid bearer token")
            if user_session.account_id:
                account = session.get(Account, user_session.account_id)
                if account is not None:
                    return Profile.model_validate_json(account.profile_json)
            return Profile.model_validate_json(user_session.profile)

    def update_profile(self, uid: str, profile: Profile) -> Profile:
        """Validate and persist profile changes (diet, allergens, budget, city, address)."""
        validate_profile_location(
            profile, max_distance_km=self.settings.max_delivery_distance_km
        )
        profile_json = profile.model_dump_json()
        now = time.time()
        with self.db.write_session() as session:
            user_session = session.get(UserSession, uid)
            if user_session is None:
                raise UnauthorizedError("Invalid bearer token")
            user_session.profile = profile_json
            if user_session.account_id:
                account = session.get(Account, user_session.account_id)
                if account is not None:
                    account.profile_json = profile_json
                    account.updated_at = now
        return profile
