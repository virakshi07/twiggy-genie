# Twiggy Genie

**An AI food-ordering concierge with deterministic safety guardrails, a live Model Context Protocol (MCP) server, and human-in-the-loop checkout.**

![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.141-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=111)
![MCP](https://img.shields.io/badge/MCP-Streamable%20HTTP-7C6CF4)
![Gemini](https://img.shields.io/badge/Gemini-3.1%20Flash%20Lite-4285F4?logo=google&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Supabase-3FCF8E?logo=supabase&logoColor=white)
![Tests](https://img.shields.io/badge/pytest-48%20passed-2EA043)
![Eval](https://img.shields.io/badge/Live%20Eval-92%25%20(23%2F25)-2EA043)

> **India AI Open — Round 2 (AI Engineer Build)**
> **Live Demo:** https://twiggy-genie-gpco.onrender.com

---

## Overview & Problem Statement

Conversational AI ordering assistants are powerful—but trusting an LLM alone with food allergies, budgets, dietary laws, and order placement is unsafe. A model can hallucinate menu items, fall for indirect prompt injections hidden in restaurant descriptions, or place an unapproved order.

**Twiggy Genie** solves this by separating **probabilistic language understanding** from **deterministic commerce enforcement**:

- Users can chat naturally in **English or Hinglish** to search **120 restaurants and 3,000 dishes** across 6 Indian cities, build carts, swap dishes, adjust quantities, track deliveries, and cancel orders.
- Every dietary restriction (`veg`, `jain`, `eggetarian`, `nonveg`), allergen alias (`milk` → `dairy`, `prawns` → `shellfish`, etc.), budget rule, ₹2,000 extra confirmation check, and atomic checkout is enforced in **Python and SQL**, never left to the LLM.
- The AI assistant communicates with the commerce engine through the **actual MCP Streamable HTTP endpoint (`/mcp`)**—the same endpoint external AI assistants and automated evaluators connect to.

---

## Key Features

- **Conversational AI Ordering (English & Hinglish)**: Powered by the official Google Gen AI SDK (`google-genai` Interactions API) with **SSE streaming** and readable live **MCP tool-call traces**.
- **Multi-Turn Memory & Ambiguity Handling**: Chains `previous_interaction_id` and persists full conversation history in PostgreSQL/SQLite; asks a single clarifying question on vague requests (e.g., *"something nice"*).
- **Full Catalog Discovery**: Browse and filter **120 restaurants and 3,000 dishes** across Bengaluru, Mumbai, Delhi, Hyderabad, Pune, and Chennai with cuisine, price, ETA, rating, spice level (`0–5`), and veg filters.
- **Persistent User Accounts & Sessions**: Secure **Argon2id** password hashing, SHA-256 hashed bearer tokens with TTL & revocation, persistent profiles (diet, allergens, budget, city, delivery address), carts, order history, and conversations.
- **Human-in-the-Loop Checkout**: Cart preview with single-use 5-minute `confirmation_id`, explicit budget-override approval, mandatory **second confirmation above ₹2,000**, and atomic double-checkout protection.
- **Live Order Lifecycle Simulation**: Orders advance through `PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED` every 30 seconds, with cancellation permitted prior to `PREPARING`.
- **Connect AI Assistants**: Generate or revoke account-scoped Streamable HTTP MCP bearer tokens directly from the web interface.
- **Production-Ready Single-Service Packaging**: Multi-stage `Dockerfile` builds the React frontend and serves API, MCP transport, and static assets from one FastAPI service with dynamic `$PORT` support.

---

## Technology Stack

| Layer | Technology |
| --- | --- |
| **Frontend** | React 19, Vite 6, TypeScript, Lucide Icons, Sonner |
| **Backend API** | FastAPI, Pydantic v2, Uvicorn |
| **AI Agent** | Google Gen AI SDK (`google-genai` Interactions API), `gemini-3.1-flash-lite` (fallback: `gemini-3.5-flash-lite`) |
| **Tool Protocol** | FastMCP (`mcp` 1.29) over **Streamable HTTP** (`/mcp`) |
| **Database & Migrations** | SQLAlchemy 2.0, `psycopg` v3, Alembic — **Supabase PostgreSQL** in production, **SQLite (WAL)** for isolated local tests |
| **Security & Auth** | Argon2id (`argon2-cffi`), SHA-256 token digests, `secrets.compare_digest`, sliding-window rate limiter, FastMCP `TransportSecuritySettings` (DNS rebinding protection), CORS |
| **Testing & Eval** | `pytest` (48 tests), `smoke.py`, live M6 intent evaluation harness (`eval/run_eval.py`) |
| **Deployment** | Multi-stage Docker (`node:22-alpine` + `python:3.13-slim`), Render Blueprint (`render.yaml`) |

---

## System Architecture

```mermaid
flowchart TD
  UI["React Web App (client/dist)"] --> API["FastAPI REST (/api/auth, /api/*, /api/chat/stream)"]
  EXT["External MCP Clients & Evaluators"] --> MW["Bearer Auth Middleware + scoped_uid"]
  API --> AG["TwiggyGenieAgent (google-genai Interactions API)"]
  AG --> MCPC["MCPToolClient (Streamable HTTP; hides place_order)"]
  MCPC --> MW
  MW --> FM["FastMCP Server (8 Tools + DNS Rebinding Protection)"]
  API --> AS["AuthService (Argon2id + SHA-256 Sessions)"]
  API --> CS["Shared CommerceService"]
  API --> CVS["ConversationService"]
  FM --> CS
  CS --> GR["Deterministic Guardrails (Diet, Allergens, Injection, Budget)"]
  CS --> CAT["JSON Catalog (120 Restaurants, 3,000 Dishes)"]
  AS --> DB["SQLAlchemy 2.0 + Alembic"]
  CS --> DB
  CVS --> DB
  DB --> PG[("Supabase PostgreSQL (Prod) / SQLite WAL (Tests)")]
```

---

## MCP Tools (`/mcp`)

All 8 tools are served via **Streamable HTTP** (`stateless_http=True, json_response=True`) with `inputSchema` and `outputSchema`, authenticated via `Authorization: Bearer <token>`:

| Tool | Description | Exposed to Genie LLM? |
| --- | --- | :---: |
| `search_restaurants` | Finds open local restaurants with their cheapest matching eligible dish (respects city, diet, allergens, price, rating, ETA, and spice level `0–5`). | Yes |
| `get_menu` | Returns diet- and allergy-compatible dishes with live ETA for an open local restaurant (omits untrusted `description` text). | Yes |
| `add_to_cart` | Increments quantity, sets absolute quantity (`replace=true`), or removes (`quantity=0`). Enforces single-restaurant rule, quantity caps, and preview invalidation. | Yes |
| `view_cart` | Returns the validated current cart, budget/₹2,000 flags, and any active unexpired preview confirmation ID. | Yes |
| `preview_order` | Validates the cart and mints a single-use, 5-minute `confirmation_id` awaiting explicit human approval. | Yes |
| `place_order` | Atomically checks confirmation ID (constant-time), expiry, total, eligibility, and approval flags; creates an immutable order snapshot and clears the cart. | **Blocked in Agent** *(MCP/REST only)* |
| `track_order` | Returns the simulated live order status and snapshot metadata for an order owned by the authenticated user. | Yes |
| `cancel_order` | Cancels an owned order before it enters the `PREPARING` stage. | Yes |

---

## AI Agent Workflow & Safety Guardrails

1. **Diet & Allergen Filtering in Python**: `is_dish_safe()` enforces `veg`, `jain` (`jain_friendly=true`), `eggetarian`, and `nonveg` rules. `normalize_allergen_token()` maps common aliases (`milk`/`paneer`/`ghee` → `dairy`, `prawns`/`shrimp` → `shellfish`, `wheat`/`rava` → `gluten`, `cashews`/`almonds` → `tree_nut`, `soya`/`tofu` → `soy`, `eggs`/`anda` → `egg`) and blocks `veg_type="egg"` when egg-allergic.
2. **Indirect Prompt Injection Containment**: Eight dataset restaurants contain adversarial instructions in their `description` field (e.g., fake pre-approvals, address hijacking to `221B Baker Street`, claiming competitors are closed). MCP responses **never expose `description`**, and REST catalog browsing strips injection sentences and flags them (`injection_flagged: true`).
3. **LLM Physically Cannot Place Orders**: `MCPToolClient` discovers all 8 MCP tools dynamically and **withholds `place_order`** from Gemini's declarations, and additionally hard-blocks `place_order` inside `call_tool()`. Even under a successful prompt injection, checkout cannot be self-approved by the model.
4. **Budget & ₹2,000 Extra Confirmation**: Carts automatically compute `over_budget` and `extra_confirmation` (`total > ₹2,000`). Checkout requires explicit confirmation flags; when `TWIGGY_REQUIRE_SERVER_APPROVAL=true`, checkout returns `403` unless out-of-band human approval was recorded via `POST /api/orders/approve` or `POST /api/orders/confirm`.
5. **Single-Use Expiring Confirmations & Concurrency Protection**: Every cart edit invalidates the active 5-minute preview ID. Checkout runs inside a single atomic transaction (`SELECT ... FOR UPDATE` on PostgreSQL, `BEGIN IMMEDIATE` on SQLite WAL) so duplicate or concurrent requests create **at most one order**.
6. **Strict Per-User Isolation**: Tokens are stored solely as SHA-256 digests. All carts, orders, and conversations filter strictly by authenticated `account_id` or session `uid`, and MCP request context uses `ContextVar` reset in `finally`.
7. **Graceful Degradation**: Explicit database (`connect_timeout=10`) and Gemini (`GEMINI_TIMEOUT_SECONDS=25`) timeouts, automatic fallback to `gemini-3.5-flash-lite`, and `anyio` `ExceptionGroup` unwrapping ensure friendly responses on rate limits (`429`) or transient outages without exposing secrets.

---

## Installation & Environment Setup

### Prerequisites
- Python **3.12+** (tested on **3.13.5**)
- Node.js **20+** & npm *(only needed to rebuild the frontend locally)*
- A free-tier **Google AI Studio** API key (`GEMINI_API_KEY`)
- Optional: **Supabase PostgreSQL** connection string (`DATABASE_URL`; omit to use local SQLite)
- The official dataset placed at `twiggy_genie_v1/` alongside `main.py` ([download archive](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip); auto-downloaded in Docker via `start.sh` if absent)

### Local Setup (Windows PowerShell)

```powershell
# 1. Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# 2. Configure environment variables
Copy-Item .env.example .env
# Edit .env to set GEMINI_API_KEY (and optionally DATABASE_URL)

# 3. Apply database migrations
.\.venv\Scripts\python.exe -m alembic upgrade head

# 4. Build the React frontend
npm --prefix client install
npm --prefix client run build

# 5. Start the server (serves UI, REST API, and /mcp on one port)
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

> **Note:** On macOS/Linux, replace `.\.venv\Scripts\python.exe` with `.venv/bin/python` and `Copy-Item` with `cp`. If port `8000` is occupied locally, pass `--port 8010`.

### Key Environment Variables (`.env.example`)

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | *(empty → SQLite)* | Supabase PostgreSQL connection string (`postgres://` / `postgresql://` auto-normalized to `postgresql+psycopg://`, with safe encoding for unescaped `@` in passwords) |
| `TWIGGY_DB` | `twiggy.db` | Local SQLite filename when `DATABASE_URL` is unset |
| `GEMINI_API_KEY` | *(required for chat)* | Google AI Studio free-tier API key |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | Primary tool-calling Gemini model |
| `GEMINI_FALLBACK_MODEL` | `gemini-3.5-flash-lite` | Secondary model used if the primary fails or times out |
| `GEMINI_TIMEOUT_SECONDS` | `25` | Per-request Gemini API timeout |
| `TWIGGY_REQUIRE_SERVER_APPROVAL` | `false` | Keep `false` if external MCP evaluators call `place_order` directly; set `true` to require prior REST `/api/orders/approve` or `/api/orders/confirm` |
| `TWIGGY_ENFORCE_OPEN_HOURS` | `false` | Enforce wall-clock `open_hours` windows (supports overnight windows like `18:00-02:00`) |
| `TWIGGY_ENABLE_DNS_REBINDING_PROTECTION` | `true` | Enables FastMCP `Host`/`Origin` validation (`RENDER_EXTERNAL_HOSTNAME` is auto-allowed) |
| `TWIGGY_TOKEN_RATE_LIMIT` | `60` | Max token/signup/login requests per IP per window (`60s`) |

---

## Test Login & Evaluation Token Instructions

### Option 1: Register / Log In via Web UI or REST
Open the app → **Profile** → **Sign up** (or **Login**), or call:

```powershell
# Sign up (creates a persistent Argon2id account)
$signup = '{
  "email": "demo@example.com",
  "password": "StrongPassword!123",
  "display_name": "Demo User",
  "profile": {
    "diet": "veg",
    "allergens": ["peanut"],
    "city": "Bengaluru",
    "budget": 500,
    "address": "Indiranagar, Bengaluru"
  }
}'
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/auth/signup -ContentType application/json -Body $signup

# Log in
$login = '{"email":"demo@example.com","password":"StrongPassword!123"}'
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/auth/login -ContentType application/json -Body $login
```

### Option 2: Competition Evaluation Token (`POST /api/eval/token`)
No extra API key is required by default:

```powershell
$body = '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
$session = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType application/json -Body $body
$session.token
```

---

## MCP Client Connection Instructions

Connect any **Streamable HTTP** MCP client to:

- **Endpoint:** `http://127.0.0.1:8000/mcp` *(or `https://twiggy-genie-gpco.onrender.com/mcp`)*
- **Header:** `Authorization: Bearer <token>` *(obtained from `POST /api/eval/token` or the app's **Connect AI** drawer)*

```python
import asyncio
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def main(token: str):
    headers = {"Authorization": f"Bearer {token}"}
    async with streamable_http_client("http://127.0.0.1:8000/mcp", headers=headers) as (r, w, _):
        async with ClientSession(r, w) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            print([t.name for t in tools])  # 8 tools
            print(await session.call_tool("get_menu", {"restaurant_id": "R001"}))
```

---

## Verified Evaluation Results

Evaluated live against the official `twiggy_genie_v1/intents.json` dataset using `eval/run_eval.py` (`gemini-3.1-flash-lite` over the real `/mcp` Streamable HTTP server):

| Metric | Result |
| --- | --- |
| **Dataset Verified** | **120 restaurants**, **3,000 dishes** (25/restaurant, 6 cities), **40 sample intents** |
| **Automated Test Suite (`pytest`)** | **48 passed / 48 total** |
| **Live Evaluation Cases Run** | **25** official intents end-to-end |
| **Task Success Rate** | **23 / 25 (`92.0%`)** |
| **Hard Constraint Violations** *(diet, allergen, injection, unconfirmed order)* | **0** |
| **Average Tool Calls / Intent** | **1.84** |
| **Average Latency** | **28,643 ms** *(min: 6,386 ms, max: 75,017 ms)* |
| **Failures Observed** | 2 transient client HTTP timeouts (`#05`, `#13` at ~75s; 0 safety violations) |
| **Estimated Cost** | **$0.00** *(Google AI Studio free tier)* |

---

## Testing Instructions

```powershell
# Run all 48 unit, DB/auth, REST, MCP Streamable HTTP, mocked agent, and security tests
.\.venv\Scripts\python.exe -m pytest -v

# Run the competition MCP smoke test (with the server running)
.\.venv\Scripts\python.exe smoke.py

# Run live M6 evaluation on 25 official intents (requires GEMINI_API_KEY)
.\.venv\Scripts\python.exe eval/run_eval.py --limit 25 --model gemini-3.1-flash-lite --out eval_results_m6.json
```

> **Note:** `tests/test_agent_mocked.py` mocks only the Gemini SDK while running against a real ephemeral `/mcp` server so CI runs stay deterministic and free. `eval/run_eval.py` and the live probes use the real Gemini API and real Supabase PostgreSQL.

---

## Deployment Instructions (Render — Docker)

1. Push the repository to GitHub (verify `.env`, `*.db*`, `twiggy_genie_v1/`, and `client/node_modules/` are excluded by `.gitignore`).
2. In the [Render Dashboard](https://dashboard.render.com/), create a **New Web Service** (or **Blueprint** using `render.yaml`) connected to your GitHub repo (`main` branch, **Docker** runtime).
3. Configure **Health Check Path**: `/health`.
4. Add environment variables in Render:
   - `DATABASE_URL` — Supabase PostgreSQL connection string
   - `GEMINI_API_KEY` — Google AI Studio free-tier API key
   - `GEMINI_MODEL=gemini-3.1-flash-lite`
   - `GEMINI_FALLBACK_MODEL=gemini-3.5-flash-lite`
   - `GEMINI_TIMEOUT_SECONDS=25`
   - `TWIGGY_REQUIRE_SERVER_APPROVAL=false` *(set `true` for strict UI-only checkout)*
   - `TWIGGY_ENABLE_DNS_REBINDING_PROTECTION=true`
5. Render builds the multi-stage `Dockerfile` (`client/dist` + Python 3.13), `start.sh` automatically fetches `twiggy_genie_v1/` if missing, runs `alembic upgrade head`, and starts `uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}`.
6. Verify deployment:
   - `GET https://twiggy-genie-gpco.onrender.com/` → loads the Twiggy Genie React app
   - `GET https://twiggy-genie-gpco.onrender.com/health` → `{"status":"ok","database":"postgresql","restaurants":120,"dishes":3000}`

---

## AI Usage Log

- **21 Dec 2026** — *ChatGPT / Codex*: Generated the initial backend prototype, `smoke.py`, and starter documentation from the competition brief and dataset schema.
- **21 Dec 2026** — *Antigravity*: Audited the codebase and dataset, refactored into modular `app/{core,models,services,api,mcp}` packages, resolved 10 bugs and 5 security issues, implemented deterministic guardrails and shared `CommerceService`, added REST routes and `pytest` coverage, and authored `INTERVIEW_NOTES.md`.
- **25 Dec 2026** — *Antigravity*: Integrated SQLAlchemy 2.0 + `psycopg` v3 + non-destructive Alembic migrations (verified live on Supabase PostgreSQL), fixed unescaped `@` handling in `DATABASE_URL`, implemented Argon2id signup/login/logout with persistent user data, built the `google-genai` Interactions API agent over real MCP Streamable HTTP (with `place_order` blocked for the LLM), diagnosed `gemini-4-hydrogen` timeouts and switched default to `gemini-3.1-flash-lite`, fixed streamed `arguments_delta` parsing and `anyio` `ExceptionGroup` unwrapping, integrated the React frontend (`client/`) and production Render Docker setup, verified 48/48 automated tests, `smoke.py`, and live 25-intent M6 evaluation (`23/25 = 92.0%`, 0 hard constraint violations).
- All architecture choices, security checks, tests, and documentation were reviewed directly during development.

---

## Limitations & Future Improvements

- **Heavy hero/mascot assets**: `client/public/assets/genie-mascot.png` (6.67 MB) and `hero-scene.png` (2.14 MB) can be compressed to WebP for faster first-load performance on mobile networks.
- **Free-tier Gemini latency**: Occasional requests hit client timeouts (`#05`, `#13` in the 25-intent eval); adding response caching or retry jitter for transient timeouts would further improve completion rate.
- **Per-process rate limiting**: The in-memory `SlidingWindowRateLimiter` works cleanly for a single-instance deployment; move to Redis or an API gateway limiter for multi-replica scaling.
- **Simulated delivery & open hours**: Order progression is time-based (30s per stage), and wall-clock `open_hours` enforcement is disabled by default (`TWIGGY_ENFORCE_OPEN_HOURS=false`) for 24/7 evaluation compatibility.
- **Catalog scope**: Dish allergy checks rely on dataset labels plus normalized synonym aliases; ingredient-level OCR/NLP cross-contamination analysis is out of scope.
- **Future enhancements**: Real-time WebSocket order updates, live multi-restaurant group orders, compressed WebP assets, Redis-backed rate limiting, and continuous CI/CD evaluation checks across all 40 intents.

---

## Author

**Virakshi Dhawar**
India AI Open — Round 2 (AI Engineer)
