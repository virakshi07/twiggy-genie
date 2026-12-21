"""Application settings loaded from environment variables (and optional .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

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


@dataclass(frozen=True)
class Settings:
    """Immutable runtime configuration shared by REST API, MCP server, and services."""

    db_path: str = "twiggy.db"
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

        return cls(
            db_path=os.getenv("TWIGGY_DB", "twiggy.db").strip() or "twiggy.db",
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
            enable_dns_rebinding_protection=_parse_bool(
                os.getenv("TWIGGY_ENABLE_DNS_REBINDING_PROTECTION"), True
            ),
            allowed_hosts=_parse_csv(
                os.getenv("TWIGGY_ALLOWED_HOSTS"),
                ["127.0.0.1:*", "localhost:*", "[::1]:*"],
            ),
            allowed_origins=_parse_csv(
                os.getenv("TWIGGY_ALLOWED_ORIGINS"),
                ["http://127.0.0.1:*", "http://localhost:*"],
            ),
            cors_origins=_parse_csv(
                os.getenv("TWIGGY_CORS_ORIGINS"),
                [
                    "http://localhost:3000",
                    "http://127.0.0.1:3000",
                    "http://localhost:5173",
                    "http://127.0.0.1:5173",
                ],
            ),
        )
