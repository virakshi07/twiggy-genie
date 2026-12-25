"""Account authentication routes: signup, login, logout, and current account info."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.middleware import get_authenticated_uid
from app.core.exceptions import RateLimitError, ValidationError
from app.models.schemas import (
    AccountInfo,
    AuthResponse,
    LoginRequest,
    SignupRequest,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/signup", response_model=AuthResponse)
def signup(body: SignupRequest, request: Request) -> AuthResponse:
    """Register a persistent user account (Argon2id password hash) and return a bearer session."""
    client_ip = request.client.host if request.client else "unknown"
    if not request.app.state.rate_limiter.check(f"signup:{client_ip}"):
        raise RateLimitError("Too many signup attempts; please retry shortly")
    try:
        return request.app.state.auth_service.signup(body)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/login", response_model=AuthResponse)
def login(body: LoginRequest, request: Request) -> AuthResponse:
    """Sign in with email + password and issue a fresh bearer session token."""
    client_ip = request.client.host if request.client else "unknown"
    if not request.app.state.rate_limiter.check(f"login:{client_ip}"):
        raise RateLimitError("Too many login attempts; please retry shortly")
    return request.app.state.auth_service.login(body)


@router.post("/logout")
def logout(request: Request, uid: str = Depends(get_authenticated_uid)) -> dict[str, str]:
    """Revoke the current bearer session token."""
    request.app.state.auth_service.logout(uid)
    return {"status": "logged_out"}


@router.get("/me", response_model=AccountInfo)
def me(request: Request, uid: str = Depends(get_authenticated_uid)) -> AccountInfo:
    """Return persistent account metadata for logged-in users."""
    info = request.app.state.auth_service.get_account_info(uid)
    if info is None:
        raise HTTPException(
            status_code=404,
            detail="Session is an ephemeral eval token without a registered account",
        )
    return info


@router.post("/mcp-token")
def create_mcp_token(
    request: Request, uid: str = Depends(get_authenticated_uid)
) -> dict[str, str]:
    """Generate a separate 24h MCP bearer token for connecting external AI assistants."""
    token = request.app.state.auth_service.issue_mcp_token(uid)
    return {"token": token}


@router.post("/revoke-others")
def revoke_other_sessions(
    request: Request, uid: str = Depends(get_authenticated_uid)
) -> dict[str, int]:
    """Revoke all other active sessions/tokens belonging to the current account."""
    revoked = request.app.state.auth_service.revoke_other_sessions(uid)
    return {"revoked": revoked}
