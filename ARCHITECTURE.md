# Twiggy Genie Architecture (Phase 2A)

```mermaid
flowchart TD
  MC["MCP Client / AI Agent"] --> MW["Bearer Auth Middleware + scoped_uid"]
  RC["REST Client / Future UI"] --> RA["REST Auth Dependency"]
  EC["Eval / Health Client"] --> RL["Rate Limiter + Optional API Key"]
  MW --> FM["FastMCP Server (8 Tools + DNS Rebinding Protection)"]
  RA --> CR["FastAPI Commerce Routes (/api/*)"]
  RL --> ER["Eval & Health Routes (/health, /api/eval/token)"]
  FM --> CS["Shared CommerceService"]
  CR --> CS
  CR --> AS["AuthService"]
  ER --> AS
  MW --> AS
  RA --> AS
  CS --> GR["Deterministic Guardrails"]
  CS --> CAT["UTF-8 JSON Catalog"]
  CS --> DB[("SQLite (WAL Mode)")]
  AS --> DB
```

## Layer Responsibilities

- **Root entrypoint (`main.py`)**: Instantiates `create_app()` with no import-time DB mutations. Schema initialization and migration run inside FastAPI's `lifespan`.
- **Core (`app/core/`)**: Environment-driven `Settings` (`.env` supported), domain exceptions (`TwiggyError` hierarchy), `ContextVar`-based `scoped_uid()` with guaranteed reset, SHA-256 token hashing, `constant_time_equals()`, thread-safe `SlidingWindowRateLimiter`, and `DatabaseManager` (SQLite WAL mode + idempotent migration for Phase 1 databases).
- **Models (`app/models/schemas.py`)**: Pydantic v2 schemas preserving the exact MCP tool contracts while adding strict bounds on allergen entries, list sizes, budgets, addresses, and cart quantities.
- **Services (`app/services/`)**:
  - `Catalog`: loads `restaurants.json` and `dishes.json` with explicit UTF-8 encoding and raises `NotFoundError` for unknown IDs.
  - `guardrails`: pure deterministic rules for diet/Jain filtering, allergen alias normalization (e.g., `milk` -> `dairy`, `prawns` -> `shellfish`), city/distance validation, overnight-aware `open_hours`, and regex-based prompt-injection detection/sanitization.
  - `AuthService`: SHA-256 token digests with TTL expiration and revocation (`revoked` flag).
  - `CommerceService`: single shared source of truth for REST and MCP covering search, menus, carts, preview preservation, out-of-band approval, atomic checkout with immutable order snapshots, simulated 30s-per-stage tracking, order history, and pre-preparation cancellation.
- **API (`app/api/`)**: `GET /health`, rate-limited `POST /api/eval/token`, and authenticated `/api/*` commerce routes including `POST /api/orders/approve` (out-of-band human approval) and `POST /api/auth/revoke`.
- **MCP (`app/mcp/server.py`)**: Streamable HTTP FastMCP server exposing the **exact 8 competition tools** (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`) with `TransportSecuritySettings` DNS rebinding protection.

## Transaction & Concurrency Strategy

- **Reads** (`authenticate`, `search_restaurants`, `get_menu`, `view_cart`, `track_order`, `list_orders`) use `read_connection()` without write locks so WAL readers proceed concurrently.
- **Writes** (`issue_eval_token`, `revoke_token`, `add_to_cart`, `preview_order`, `approve_order`, `place_order`, `cancel_order`) use `isolation_level=None` with explicit `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK`.
- **Checkout atomicity**: `place_order` verifies the single-use expiring `confirmation_id` (constant-time), revalidates dish safety, restaurant availability, total, and approvals, writes the immutable order row + snapshot, and clears the cart inside one transaction. Concurrent second checkouts see no active preview and fail cleanly.

## Security & Prompt-Injection Model

- **Data minimization**: MCP responses never include untrusted restaurant `description` fields (8 dataset restaurants carry embedded injections).
- **Catalog sanitization**: `GET /api/restaurants?mode=catalog` strips injection-like sentences and reports `injection_flagged`.
- **Approval separation**: When `TWIGGY_REQUIRE_SERVER_APPROVAL=true`, `place_order` requires prior out-of-band approval via `POST /api/orders/approve` and rejects model-asserted flags with `403`. Default is `false` to preserve the competition smoke test contract.
- **Host/CORS protection**: FastMCP validates `Host` / `Origin` via `TransportSecuritySettings`; FastAPI applies explicit `CORSMiddleware` origins with `allow_credentials=False`.

## Remaining Roadmap

- **Phase 2B**: Gemini AI agent ("Genie"), system-prompt hardening, clarifying-question workflow, and M6 evaluation runner (`>= 25` of 40 sample intents).
- **Phase 3**: User account login/signup, persistent PostgreSQL backend (optional deployment upgrade), frontend UI, and production deployment config.
