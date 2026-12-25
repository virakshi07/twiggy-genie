"""Health check and evaluation token issuance routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from app.core.exceptions import RateLimitError, UnauthorizedError, ValidationError
from app.core.security import constant_time_equals
from app.models.schemas import HealthResponse, Profile, TokenResponse

router = APIRouter(tags=["eval"])


@router.get("/health", response_model=HealthResponse)
def health(request: Request) -> HealthResponse:
    """Lightweight liveness/readiness endpoint showing DB backend and loaded catalog counts."""
    catalog = request.app.state.catalog
    settings = request.app.state.settings
    return HealthResponse(
        status="ok",
        database=settings.db_backend,
        restaurants=len(catalog.restaurants),
        dishes=len(catalog.dishes),
    )


@router.post("/api/eval/token", response_model=TokenResponse)
def issue_eval_token(profile: Profile, request: Request) -> TokenResponse:
    """Issue a bearer token for an evaluation or client session (rate-limited)."""
    settings = request.app.state.settings
    if settings.eval_api_key:
        supplied = request.headers.get("x-eval-api-key", "")
        if not constant_time_equals(supplied, settings.eval_api_key):
            raise UnauthorizedError("Invalid evaluation API key")

    client_ip = request.client.host if request.client else "unknown"
    if not request.app.state.rate_limiter.check(client_ip):
        raise RateLimitError("Too many token requests; please retry shortly")

    try:
        token = request.app.state.auth_service.issue_eval_token(profile)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return TokenResponse(token=token)
