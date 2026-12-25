# Twiggy Genie Architecture (Phase 2B–4)

```mermaid
flowchart TD
  UI["React Frontend (client/dist served by FastAPI)"] --> REST["FastAPI REST (/api/auth, /api/*, /api/chat*)"]
  UI --> MC_EXT["External MCP Client / Eval Harness"]
  REST --> AG["TwiggyGenieAgent (google-genai Interactions API)"]
  AG --> MCP_C["MCPToolClient (Streamable HTTP; hides place_order)"]
  MCP_C --> MW["Bearer Auth Middleware + scoped_uid"]
  MC_EXT --> MW
  MW --> FM["FastMCP Server (8 Exact Tools + DNS Rebinding Protection)"]
  REST --> AS["AuthService (Argon2id + SHA-256 Sessions)"]
  REST --> CS["Shared CommerceService"]
  REST --> CV["ConversationService"]
  FM --> CS
  CS --> GR["Deterministic Guardrails"]
  CS --> CAT["UTF-8 JSON Catalog (120 / 3,000)"]
  AS --> SA["SQLAlchemy 2.0 + Alembic"]
  CS --> SA
  CV --> SA
  SA --> PG[("Supabase PostgreSQL (prod) / SQLite WAL (tests)")]
```

## Key Architectural Decisions

- **Dual-Database Persistence (`DatabaseManager`)**: Uses SQLAlchemy 2.0 + psycopg v3 against Supabase PostgreSQL when `DATABASE_URL` is set, and falls back to SQLite (WAL mode) when empty (used by isolated `pytest` runs). `normalize_database_url()` converts `postgres://` / `postgresql://` to `postgresql+psycopg://` and safely percent-encodes unescaped `@` characters inside passwords.
- **Non-Destructive Alembic Migrations**: `alembic/versions/0001_initial_schema.py` inspects existing tables/columns/indexes and upgrades legacy Phase 1/2A databases in place without dropping rows.
- **Accounts vs. Eval Sessions**: Registered users (`accounts` table) store Argon2id password hashes and persistent `profile_json`, `cart_json`, and account-scoped `orders` + `conversations`. Competition eval tokens (`POST /api/eval/token`) create ephemeral `users` rows with `account_id = NULL` so zero friction is added to automated judging.
- **Defense-in-Depth AI Agent (`app/agent/`)**:
  - Connects to the live `/mcp` Streamable HTTP endpoint using the user's own Bearer token.
  - Dynamically converts MCP `inputSchema`s to Gemini Interactions tool declarations, **withholding `place_order`** from the LLM.
  - Even if a prompt injection tricked the model into emitting `place_order`, `MCPToolClient.call_tool()` hard-blocks it before any HTTP call.
  - Human checkout happens exclusively out-of-band via `POST /api/orders/confirm` (or `/api/orders/approve` -> `/api/orders`).
- **Concurrency & Atomicity**:
  - SQLite tests use `BEGIN IMMEDIATE` in `write_session()`.
  - PostgreSQL uses `SELECT ... FOR UPDATE` (`with_for_update()`) inside transactions so concurrent double-clicks cannot duplicate orders.
- **Graceful Degradation**:
  - Explicit timeouts on Postgres (`connect_timeout=10`) and Gemini (`GEMINI_TIMEOUT_SECONDS=25`).
  - `anyio` `ExceptionGroup` unwrapping in `_classify_gemini_error()` cleanly detects `429 RESOURCE_EXHAUSTED`, auth errors, and timeouts without leaking secrets.
- **Deployment (Render / Docker)**:
  - Multi-stage `Dockerfile`: Stage 1 (`node:22-alpine`) builds `client/dist`; Stage 2 (`python:3.13-slim`) installs `requirements.txt`, copies `app/`, `alembic/`, and `client/dist`.
  - `start.sh` automatically fetches the official dataset archive if `twiggy_genie_v1/` is absent, runs `alembic upgrade head`, and starts `uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}`.
  - `app/core/config.py` automatically trusts `RENDER_EXTERNAL_HOSTNAME` for FastMCP DNS rebinding protection and CORS.
