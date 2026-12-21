# Twiggy Genie • Phase 2A Modular Backend

Use Python 3.13 (tested on 3.13.5; 3.12+ works). The starter ZIP includes the original dataset locally. For a clean clone extract [the official dataset](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip) beside `main.py`, preserving `twiggy_genie_v1/`. The dataset and SQLite database are gitignored.

## Structure

- `main.py` — thin root entrypoint exporting `app` (`uvicorn main:app`)
- `app/core/` — config (`.env`), exceptions, `ContextVar` scoping, security/rate limiter, SQLite WAL manager & migration
- `app/models/` — Pydantic v2 schemas for REST & MCP
- `app/services/` — catalog loader, deterministic guardrails, auth service, shared `CommerceService`
- `app/api/` — bearer middleware, `/health`, `/api/eval/token`, and REST `/api/*` commerce routes
- `app/mcp/` — FastMCP Streamable HTTP server with the exact 8 competition tools
- `tests/` — pytest unit, REST, MCP Streamable HTTP, and security/concurrency tests
- `INTERVIEW_NOTES.md` — plain-English design explanation and interview Q&A

## Windows PowerShell Quickstart

Run from the folder containing `main.py`:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn main:app
```

In a second terminal, run the test suite, competition smoke test, or create an eval token:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe smoke.py
$body = '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
$session = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType application/json -Body $body
$session.token
```

## Competition Contract (Preserved)

- `POST /api/eval/token` — rate-limited session issuance returning `{"token": "..."}`
- `http://127.0.0.1:8000/mcp` — Streamable HTTP with `Authorization: Bearer <token>`
- Exactly **8 MCP tools** with input/output schemas: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`

## Additional REST Endpoints

- `GET /health`
- `GET /api/profile` | `POST /api/auth/revoke`
- `GET /api/restaurants` (`?mode=search|catalog`) | `GET /api/restaurants/{restaurant_id}/menu`
- `GET /api/cart` | `POST /api/cart/items`
- `POST /api/orders/preview` | `POST /api/orders/approve` (out-of-band human approval) | `POST /api/orders`
- `GET /api/orders` | `GET /api/orders/{order_id}` | `POST /api/orders/{order_id}/cancel`

## Optional Environment Variables

Copy `.env.example` to `.env` to override defaults:
- `TWIGGY_DB`, `TWIGGY_DATA_DIR`, `BASE_URL`
- `TWIGGY_TOKEN_TTL_SECONDS` (default `86400`), `TWIGGY_TOKEN_RATE_LIMIT` (`60`), `TWIGGY_TOKEN_RATE_WINDOW_SECONDS` (`60`)
- `TWIGGY_EVAL_API_KEY` (optional `X-Eval-Api-Key` requirement on `/api/eval/token`)
- `TWIGGY_REQUIRE_SERVER_APPROVAL` (`false` by default for competition compatibility; set `true` to enforce out-of-band human approval via `POST /api/orders/approve`)
- `TWIGGY_ENFORCE_OPEN_HOURS` (`false` by default)
- `TWIGGY_ALLOWED_HOSTS`, `TWIGGY_ALLOWED_ORIGINS`, `TWIGGY_CORS_ORIGINS`

## Status

Phase 2A backend refactor, deterministic guardrails, REST routes, security hardening, and pytest suite are complete. Gemini AI agent integration, M6 sample-intent eval runner, user accounts/login, PostgreSQL, frontend UI, and deployment are pending.

## AI usage log

- 21 Dec • ChatGPT/Codex generated the initial backend, smoke test and documentation using the brief and supplied JSON.
- 21 Dec (Phase 2A) • Antigravity inspected the starter, verified dataset counts (120/3000/40) and smoke test, refactored the backend into `app/{core,models,services,api,mcp}` + `tests/`, fixed all 10 Phase 1 bugs and 5 security concerns, added deterministic guardrails and shared `CommerceService`, added REST routes and out-of-band approval mode, added `INTERVIEW_NOTES.md`, and updated docs.
