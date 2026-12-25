# Twiggy Genie • Phase 2B–4 Backend & Gemini Agent

Use Python 3.13 (tested on 3.13.5). The starter ZIP includes the original dataset locally (`twiggy_genie_v1/`). Never commit `.env`, `*.db*`, or `twiggy_genie_v1/`.

## Structure

- `main.py` — thin root entrypoint (`uvicorn main:app`)
- `alembic.ini` & `alembic/` — non-destructive Alembic migrations (`0001_initial_schema`)
- `app/core/` — env config (`DATABASE_URL` URL normalization with safe `@` encoding, `GEMINI_*`), exceptions, `ContextVar` scoping, Argon2id password hashing + SHA-256 token digests + rate limiter, SQLAlchemy 2.0 `DatabaseManager` (Supabase PostgreSQL + SQLite WAL fallback)
- `app/db/models.py` — SQLAlchemy 2.0 ORM tables: `accounts`, `users`, `orders`, `conversations`, `conversation_messages`
- `app/models/schemas.py` — Pydantic v2 schemas for auth, profile, commerce, MCP, and chat
- `app/services/` — UTF-8 JSON catalog, deterministic guardrails, `AuthService`, shared `CommerceService`, `ConversationService`
- `app/api/` — `/health`, `/api/eval/token`, `/api/auth/*`, `/api/*` commerce (incl. `/api/orders/confirm`), `/api/chat` & `/api/chat/stream` (SSE), `/api/conversations*`
- `app/mcp/server.py` — FastMCP Streamable HTTP server with the **exact 8 competition tools**
- `app/agent/` — official `google-genai` Interactions API agent (`prompts.py`, real `MCPToolClient` withholding `place_order`, `TwiggyGenieAgent`)
- `tests/` — pytest unit, DB/auth, REST, MCP Streamable HTTP, mocked agent, and security/concurrency tests
- `INTERVIEW_NOTES.md` — plain-English design explanation and interview Q&A

## Windows PowerShell Quickstart

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

In a second terminal:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe smoke.py
```

## Mandatory Competition Contract (Preserved)

- `POST /api/eval/token` — rate-limited session issuance returning `{"token": "..."}` (no extra API key required by default)
- `http://127.0.0.1:8000/mcp` — Streamable HTTP with `Authorization: Bearer <token>`
- Exactly **8 MCP tools**: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`

## New Endpoints (Phase 2B & Phase 3)

- **Auth**: `POST /api/auth/signup`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`
- **Profile & Commerce**: `GET/PUT /api/profile`, `GET /api/restaurants` (`?mode=search|catalog`), `GET /api/restaurants/{id}/menu`, `GET /api/cart`, `POST /api/cart/items`, `POST /api/orders/preview`, `POST /api/orders/approve`, `POST /api/orders/confirm`, `POST /api/orders`, `GET /api/orders`, `GET /api/orders/{id}`, `POST /api/orders/{id}/cancel`
- **AI Agent**: `GET /api/agent/health`, `POST /api/chat`, `POST /api/chat/stream` (SSE), `GET /api/conversations`, `GET /api/conversations/{id}`

## Environment Variables (see `.env.example`)

- `DATABASE_URL` — Supabase PostgreSQL URL (leave empty to use local SQLite `TWIGGY_DB`)
- `GEMINI_API_KEY` — Google AI Studio free-tier API key
- `GEMINI_MODEL` — default `gemini-3.1-flash-lite` (fast verified free-tier tool-calling model)
- `GEMINI_FALLBACK_MODEL` — default `gemini-3.5-flash-lite`
- `GEMINI_TIMEOUT_SECONDS` — default `25`
- `TWIGGY_REQUIRE_SERVER_APPROVAL` — `false` by default for competition `smoke.py`; set `true` in production UI to block checkout without out-of-band `/api/orders/approve` or `/api/orders/confirm`

## Deployment on Render (Docker)

1. Push this repository to GitHub (confirm `.env`, `*.db*`, `twiggy_genie_v1/`, and `client/node_modules/` are NOT tracked).
2. In Render, create a **New Web Service** (or Blueprint using `render.yaml`) connected to the repository.
3. Set these **Environment Variables** in Render (keep secrets private):
   - `DATABASE_URL` — your Supabase PostgreSQL connection string
   - `GEMINI_API_KEY` — your Google AI Studio free-tier API key
   - `GEMINI_MODEL=gemini-3.1-flash-lite`
   - `GEMINI_FALLBACK_MODEL=gemini-3.5-flash-lite`
   - `GEMINI_TIMEOUT_SECONDS=25`
   - `TWIGGY_REQUIRE_SERVER_APPROVAL=false` *(keep `false` if automated evaluators call MCP `place_order` directly; set `true` for strict UI-only checkout)*
   - `TWIGGY_ENABLE_DNS_REBINDING_PROTECTION=true` *(Render's `RENDER_EXTERNAL_HOSTNAME` is auto-trusted by `app/core/config.py`)*
4. Render builds the multi-stage `Dockerfile` (`client/dist` + Python 3.13), `start.sh` fetches the official dataset archive if absent, runs `alembic upgrade head`, and starts `uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}` with health check `/health`.

## M6 Evaluation Results (Live — `gemini-3.1-flash-lite` + real `/mcp`)

Run: `.\.venv\Scripts\python.exe eval/run_eval.py --limit 25 --model gemini-3.1-flash-lite`
- **Task success**: `23 / 25` (`92.0%`)
- **Hard constraint violations** (diet, allergen, injection, unconfirmed order): **`0`**
- **Average tool calls / intent**: `1.84`
- **Average latency**: `28,643 ms` (`min 6,386 ms`, `max 75,017 ms`)
- **Failures**: 2 transient client timeouts (`#05`, `#13` at ~75s; 0 safety violations)
- **Estimated cost**: `$0.00` (free-tier API key)

## AI usage log

- 21 Dec • ChatGPT/Codex generated initial backend, smoke test, and docs.
- 21 Dec (Phase 2A) • Antigravity refactored into modular `app/` + `tests/`, fixed all 10 Phase 1 bugs & 5 security concerns, added deterministic guardrails & shared `CommerceService`, wrote `INTERVIEW_NOTES.md`.
- 25 Dec (Phase 2B–4) • Antigravity added SQLAlchemy 2.0 + psycopg v3 + Alembic migrations (verified live on Supabase PostgreSQL), fixed unencoded `@` handling in `DATABASE_URL`, implemented Argon2id signup/login/logout with persistent profiles/carts/orders/conversations, integrated official `google-genai` Interactions API agent over real MCP Streamable HTTP (with `place_order` deterministically withheld from the LLM), added SSE streaming + readable tool traces + English/Hinglish prompts, diagnosed `gemini-4-hydrogen` timeout and switched default to `gemini-3.1-flash-lite`, unwrapped `anyio` `ExceptionGroup` errors for rate-limit handling, and expanded pytest to 47 tests.
- 25 Dec (Frontend & Deployment) • Antigravity integrated the `client/` React frontend without redesigning its UI, added `/api/state`, `/api/menu` (all 3,000 dishes / 120 restaurants), `/api/auth/mcp-token`, `/api/auth/revoke-others`, served `client/dist` through FastAPI, added multi-stage `Dockerfile`, `start.sh`, `render.yaml`, `.dockerignore`, ran `npm run build`, passed `48/48` pytest tests and `smoke.py`, verified the live rendered UI screenshot and all live API endpoints, and ran M6 evaluation on 25 official intents (`23/25 = 92.0%`, `0` hard constraint violations).
