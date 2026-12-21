"""FastAPI application factory wiring core, services, REST routes, and MCP transport."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

from app.api.commerce_routes import router as commerce_router
from app.api.eval_routes import router as eval_router
from app.api.middleware import extract_bearer_token
from app.core.config import Settings
from app.core.context import scoped_uid
from app.core.database import DatabaseManager
from app.core.exceptions import TwiggyError, UnauthorizedError
from app.core.security import SlidingWindowRateLimiter
from app.mcp.server import create_mcp_server
from app.services.auth_service import AuthService
from app.services.catalog import Catalog
from app.services.commerce_service import CommerceService


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construct and configure the Twiggy Genie FastAPI + FastMCP application."""
    cfg = settings if settings is not None else Settings.from_env()
    db = DatabaseManager(cfg.db_path)
    catalog = Catalog(cfg.data_dir)
    rate_limiter = SlidingWindowRateLimiter(
        max_requests=cfg.token_rate_limit,
        window_seconds=cfg.token_rate_window_seconds,
    )
    auth_service = AuthService(db, cfg)
    commerce_service = CommerceService(db, catalog, cfg)
    mcp_server = create_mcp_server(commerce_service, cfg)
    mcp_transport = mcp_server.streamable_http_app()

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI):
        db.init_db()
        async with mcp_transport.router.lifespan_context(fastapi_app):
            yield

    app = FastAPI(title="Twiggy Genie Commerce API", version="2.0.0", lifespan=lifespan)

    app.state.settings = cfg
    app.state.db = db
    app.state.catalog = catalog
    app.state.rate_limiter = rate_limiter
    app.state.auth_service = auth_service
    app.state.commerce_service = commerce_service
    app.state.mcp_server = mcp_server

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Eval-Api-Key"],
    )

    @app.exception_handler(TwiggyError)
    async def twiggy_error_handler(_request: Request, exc: TwiggyError) -> JSONResponse:
        return JSONResponse({"error": str(exc)}, status_code=exc.status_code)

    @app.middleware("http")
    async def authenticate_mcp(request: Request, call_next):
        if request.url.path.startswith("/mcp"):
            try:
                token = extract_bearer_token(request.headers.get("authorization", ""))
                uid = auth_service.authenticate(token)
            except UnauthorizedError:
                return JSONResponse({"error": "Invalid bearer token"}, status_code=401)
            with scoped_uid(uid):
                return await call_next(request)
        return await call_next(request)

    app.include_router(eval_router)
    app.include_router(commerce_router)
    app.mount("/", mcp_transport)
    return app
