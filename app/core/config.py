"""Application settings loaded from environment variables (and optional .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(raw: str | None, default: int) -> int:
    if raw is None or raw.strip() == "":
        return default
    return int(raw.strip())


def _parse_csv(raw: str | None, default: list[str]) -> list[str]:
    if raw is None or raw.strip() == "":
        return list(default)
    return [item.strip() for item in raw.split(",") if item.strip()]


def normalize_database_url(raw_url: str) -> str:
    """Normalize Postgres URLs (e.g. Supabase) for psycopg v3 and safely encode unescaped '@' in passwords."""
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]

    if url.startswith("postgresql+psycopg://"):
        prefix = "postgresql+psycopg://"
        remainder = url[len(prefix) :]
        # Separate authority (userinfo@host:port) from path/query.
        slash_idx = remainder.find("/")
        if slash_idx != -1:
            authority, rest = remainder[:slash_idx], remainder[slash_idx:]
        else:
            authority, rest = remainder, ""
        if authority.count("@") > 1:
            userinfo, hostport = authority.rsplit("@", 1)
            if ":" in userinfo:
                user, password = userinfo.split(":", 1)
                authority = f"{quote(user, safe='._-')}:{quote(password, safe='')}@{hostport}"
            url = f"{prefix}{authority}{rest}"
    return url


@dataclass(frozen=True)
class Settings:
    """Immutable runtime configuration shared by REST API, MCP server, agent, and services."""

    db_path: str = "twiggy.db"
    database_url: str = ""
    data_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "twiggy_genie_v1")
    token_ttl_seconds: int = 86400
    token_rate_limit: int = 60
    token_rate_window_seconds: int = 60
    preview_ttl_seconds: int = 300
    extra_confirmation_threshold: int = 2000
    max_item_quantity: int = 50
    max_cart_items: int = 100
    max_delivery_distance_km: float = 60.0
    order_stage_seconds: int = 30
    require_server_approval: bool = False
    enforce_open_hours: bool = False
    eval_api_key: str = ""
    # Gemini AI Agent configuration (Phase 3)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.1-flash-lite"
    gemini_fallback_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_seconds: int = 25
    agent_max_tool_steps: int = 6
    mcp_base_url: str = "http://127.0.0.1:8000"
    # Transport & CORS security
    enable_dns_rebinding_protection: bool = True
    allowed_hosts: list[str] = field(
        default_factory=lambda: ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    )
    allowed_origins: list[str] = field(
        default_factory=lambda: ["http://127.0.0.1:*", "http://localhost:*"]
    )
    cors_origins: list[str] = field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )

    def resolved_database_url(self) -> str:
        """Return the effective SQLAlchemy URL (DATABASE_URL if set, else local SQLite)."""
        if self.database_url and self.database_url.strip():
            return normalize_database_url(self.database_url)
        db_file = Path(self.db_path)
        if not db_file.is_absolute():
            return f"sqlite:///{self.db_path}"
        return f"sqlite:///{db_file.as_posix()}"

    @property
    def db_backend(self) -> str:
        url = self.resolved_database_url()
        if url.startswith("postgresql"):
            return "postgresql"
        return "sqlite"

    @classmethod
    def from_env(cls, *, load_env_file: bool = True) -> "Settings":
        """Build Settings from environment variables (optionally reading .env first)."""
        if load_env_file:
            load_dotenv()

        raw_data_dir = os.getenv("TWIGGY_DATA_DIR", "").strip()
        if raw_data_dir:
            data_path = Path(raw_data_dir)
            if not data_path.is_absolute():
                data_path = PROJECT_ROOT / data_path
        else:
            data_path = PROJECT_ROOT / "twiggy_genie_v1"

        allowed_hosts = _parse_csv(
            os.getenv("TWIGGY_ALLOWED_HOSTS"),
            ["127.0.0.1:*", "localhost:*", "[::1]:*"],
        )
        allowed_origins = _parse_csv(
            os.getenv("TWIGGY_ALLOWED_ORIGINS"),
            ["http://127.0.0.1:*", "http://localhost:*"],
        )
        cors_origins = _parse_csv(
            os.getenv("TWIGGY_CORS_ORIGINS"),
            [
                "http://localhost:3000",
                "http://127.0.0.1:3000",
                "http://localhost:5173",
                "http://127.0.0.1:5173",
            ],
        )

        # Auto-allow Render external hostname when running on Render.
        render_host = os.getenv("RENDER_EXTERNAL_HOSTNAME", "").strip()
        if render_host:
            for candidate in (render_host, f"{render_host}:*"):
                if candidate not in allowed_hosts:
                    allowed_hosts.append(candidate)
            render_origin = f"https://{render_host}"
            if render_origin not in allowed_origins:
                allowed_origins.append(render_origin)
            if render_origin not in cors_origins:
                cors_origins.append(render_origin)

        return cls(
            db_path=os.getenv("TWIGGY_DB", "twiggy.db").strip() or "twiggy.db",
            database_url=os.getenv("DATABASE_URL", "").strip(),
            data_dir=data_path,
            token_ttl_seconds=_parse_int(os.getenv("TWIGGY_TOKEN_TTL_SECONDS"), 86400),
            token_rate_limit=_parse_int(os.getenv("TWIGGY_TOKEN_RATE_LIMIT"), 60),
            token_rate_window_seconds=_parse_int(
                os.getenv("TWIGGY_TOKEN_RATE_WINDOW_SECONDS"), 60
            ),
            require_server_approval=_parse_bool(
                os.getenv("TWIGGY_REQUIRE_SERVER_APPROVAL"), False
            ),
            enforce_open_hours=_parse_bool(
                os.getenv("TWIGGY_ENFORCE_OPEN_HOURS"), False
            ),
            eval_api_key=os.getenv("TWIGGY_EVAL_API_KEY", "").strip(),
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite").strip()
            or "gemini-3.1-flash-lite",
            gemini_fallback_model=os.getenv(
                "GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite"
            ).strip(),
            gemini_timeout_seconds=_parse_int(
                os.getenv("GEMINI_TIMEOUT_SECONDS"), 25
            ),
            agent_max_tool_steps=_parse_int(
                os.getenv("TWIGGY_AGENT_MAX_TOOL_STEPS"), 6
            ),
            mcp_base_url=os.getenv("BASE_URL", "http://127.0.0.1:8000").strip().rstrip("/")
            or "http://127.0.0.1:8000",
            enable_dns_rebinding_protection=_parse_bool(
                os.getenv("TWIGGY_ENABLE_DNS_REBINDING_PROTECTION"), True
            ),
            allowed_hosts=allowed_hosts,
            allowed_origins=allowed_origins,
            cors_origins=cors_origins,
        )
