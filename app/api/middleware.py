"""Bearer authentication helpers and MCP middleware."""

from __future__ import annotations

from fastapi import Request

from app.core.exceptions import UnauthorizedError


def extract_bearer_token(auth_header: str) -> str:
    """Parse an Authorization: Bearer <token> header strictly."""
    scheme, _, token = auth_header.partition(" ")
    cleaned = token.strip()
    if scheme.lower() != "bearer" or not cleaned:
        raise UnauthorizedError("Invalid bearer token")
    return cleaned


def get_authenticated_uid(request: Request) -> str:
    """FastAPI dependency authenticating REST commerce routes."""
    token = extract_bearer_token(request.headers.get("authorization", ""))
    return request.app.state.auth_service.authenticate(token)
