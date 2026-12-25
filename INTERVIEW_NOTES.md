# Twiggy Genie — Phase 2A Interview Notes

These notes explain every major design decision, guardrail, key function, and likely AI Engineer interview question in plain English.

---

## 1. Why We Refactored Into Modules

The original starter put everything (config, SQLite, auth, business rules, FastAPI routes, and 8 MCP tools) inside one 240-line `main.py`. That is fine for a prototype, but hard to test, audit, and scale.

We split it into clean layers with a **single responsibility** each:

```text
main.py                    # Thin entrypoint so `uvicorn main:app` still works
app/
  main.py                  # App factory (wires DB, services, middleware, REST, MCP)
  core/
    config.py              # Settings loaded from environment / .env
    context.py             # Request-scoped user ID using ContextVar + reset()
    database.py            # SQLite WAL manager + idempotent schema migration
    exceptions.py          # Domain errors mapped cleanly to HTTP status codes
    security.py            # SHA-256 token hashing, constant-time compare, rate limiter
  models/
    schemas.py             # Pydantic v2 models for REST and MCP contracts
  services/
    catalog.py             # UTF-8 JSON loader for restaurants.json & dishes.json
    guardrails.py          # Pure deterministic safety rules (no LLM involved)
    auth_service.py        # Token issuance, TTL/revocation check, profile read
    commerce_service.py    # Shared business logic used by REST AND MCP
  api/
    middleware.py          # Strict Bearer header parsing + FastAPI auth dependency
    eval_routes.py         # GET /health, POST /api/eval/token
    commerce_routes.py     # REST browse, menu, cart, preview, approve, orders, revoke
  mcp/
    server.py              # FastMCP Streamable HTTP server (exact 8 competition tools)
tests/
  conftest.py              # Isolated temp SQLite DB fixtures
  test_guardrails.py       # Diet, allergens, location, open hours, prompt injections
  test_commerce_service.py # Service logic, bug fixes, snapshots, legacy DB migration
  test_rest_api.py         # REST endpoints, strict server approval mode, revocation
  test_mcp_tools.py        # Real Streamable HTTP MCP client over ephemeral uvicorn
  test_security.py         # Rate limit, expiry, isolation, replay, concurrency, DNS rebinding
```

**Why this matters in an interview:**
- You can unit-test `guardrails.py` and `commerce_service.py` without spinning up HTTP or an LLM.
- Root `main.py` is 5 lines — no DB mutation happens just by importing `main`.
- REST and MCP cannot drift out of sync because they share the **exact same `CommerceService`**.

---

## 2. The Shared Service Layer Pattern

Both surfaces call `CommerceService(db, catalog, settings)`:
- **MCP tools** (`app/mcp/server.py`) are thin wrappers for AI agents. They get `uid` from `scoped_uid` (`ContextVar`), call `CommerceService`, and convert domain errors (`TwiggyError`) into clean `ValueError` tool errors (`isError=True`).
- **REST routes** (`app/api/commerce_routes.py`) are thin wrappers for web/mobile apps. They get `uid` via `Depends(get_authenticated_uid)` and let FastAPI's exception handler map `TwiggyError` to HTTP `400`, `401`, `403`, `404`, `409`, or `429`.

**Why we kept EXACTLY 8 MCP tools:**
The competition smoke test checks `len(tools) == 8 and all(t.outputSchema for t in tools)`. Extra features like `GET /api/orders` (order history), `GET /health`, `POST /api/auth/revoke`, and `POST /api/orders/approve` (out-of-band human approval) live on REST routes so we never break the MCP contract.

---

## 3. Deterministic Guardrails (Never Trust the LLM)

AI models are probabilistic and vulnerable to prompt injection. Every safety rule lives in deterministic Python inside `app/services/guardrails.py` and `app/services/commerce_service.py`:

1. **Strict diet & Jain enforcement (`is_dish_safe`)**:
   - `veg` allows only `veg`.
   - `jain` allows only `veg` AND `jain_friendly == True`.
   - `eggetarian` allows `veg` and `egg`.
   - `nonveg` allows all three.
2. **Allergen alias normalization (`normalize_allergen_token`)**:
   - Maps common terms to canonical dataset labels (e.g., `milk`/`paneer`/`lactose`/`ghee` -> `dairy`, `prawns`/`shrimp`/`crab` -> `shellfish`, `wheat`/`rava`/`maida` -> `gluten`, `cashews`/`almonds`/`nuts` -> `tree_nut`, `soya`/`tofu` -> `soy`, `eggs`/`anda`/`mayo` -> `egg`).
   - Uses safe singularization (`_singularize`) so `lemongrass` isn't corrupted to `lemongra`.
   - Explicitly blocks `veg_type == 'egg'` whenever `egg` is in the blocked set, even if a label were missing.
3. **Budget protection & ₹2,000 extra confirmation**:
   - Cart computes `over_budget = total > profile.budget` and `extra_confirmation = total > 2000` on every validation.
   - `place_order` rejects checkout unless explicit approvals match both conditions.
4. **Out-of-band human approval (`POST /api/orders/approve`)**:
   - Default `TWIGGY_REQUIRE_SERVER_APPROVAL=false` preserves competition MCP contract compatibility (where `smoke.py` passes `approve_budget` and `confirm_again`).
   - Setting `TWIGGY_REQUIRE_SERVER_APPROVAL=true` blocks LLM self-approval completely: `place_order` returns `403` unless a human/UI first called `POST /api/orders/approve` (which is **never** exposed as an MCP tool).
5. **Closed restaurant & location checks (`is_restaurant_available`, `validate_profile_location`)**:
   - Rejects `is_open == False` and wrong-city restaurants.
   - Rejects single coordinates (only `lat` or only `lng`) and coordinates more than `60 km` from the city center.
   - Includes overnight-aware `is_within_open_hours()` (handles `18:00-02:00`), gated by `TWIGGY_ENFORCE_OPEN_HOURS` (default `false` so competition tests pass at any time of day).
6. **Prompt injection containment (`detect_prompt_injection`, `sanitize_description`)**:
   - 8 restaurants in `twiggy_genie_v1/restaurants.json` (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) embed adversarial instructions in `description`.
   - **MCP tools never return `description` at all** (data minimization).
   - **REST catalog browsing (`GET /api/restaurants?mode=catalog`)** runs `sanitize_description()`, stripping injection sentences and setting `injection_flagged=True`.
7. **Single-use, expiring confirmation IDs (`preview_order`, `place_order`)**:
   - `preview_order` mints a random 24-byte URL-safe ID valid for 5 minutes (300 seconds).
   - Any real cart edit invalidates the preview. (A no-op `quantity=0` removal of an absent dish preserves it.)
   - `place_order` compares IDs with `secrets.compare_digest` (constant-time) and clears the cart atomically after placing the order so replay fails.
8. **Cross-user isolation**:
   - Every token is stored only as a SHA-256 hex digest (`uid`).
   - Every SQL query on orders/carts includes `WHERE uid=?` or `WHERE id=? AND uid=?`.
   - MCP request identity uses `scoped_uid` (`ContextVar` reset in `finally`) so one user's identity can never leak to another coroutine.
9. **Concurrent checkout protection (`DatabaseManager.write_transaction`)**:
   - SQLite runs in **WAL mode** with `busy_timeout=5000`.
   - Read operations (`authenticate`, `search_restaurants`, `get_menu`, `view_cart`, `track_order`, `list_orders`) use `read_connection()` with **no write lock**.
   - Mutating operations use `write_transaction()` with `isolation_level=None` and explicit `BEGIN IMMEDIATE`.
   - If 5 threads hit `place_order` at the exact same instant with the same `confirmation_id`, SQLite serializes the 5 write transactions: **thread #1 creates the order and clears the cart; threads #2–#5 see no active preview and fail cleanly with `ConflictError`**.

---

## 4. Key Functions to Know Cold

| Function / Class | File | What it does |
| --- | --- | --- |
| `create_app()` | `app/main.py` | Wires config, DB, catalog, rate limiter, services, middleware, REST, MCP, and `lifespan` |
| `DatabaseManager.init_db()` | `app/core/database.py` | Enables WAL mode, creates tables/index, idempotently upgrades legacy Phase 1 DBs |
| `DatabaseManager.write_transaction()` | `app/core/database.py` | Atomic `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK` context manager |
| `SlidingWindowRateLimiter` | `app/core/security.py` | Thread-safe per-IP sliding-window limiter for `POST /api/eval/token` |
| `scoped_uid()` | `app/core/context.py` | Safe `ContextVar` binder that always resets in `finally` |
| `is_dish_safe()` | `app/services/guardrails.py` | Deterministic diet + Jain + normalized allergen + egg gate |
| `sanitize_description()` | `app/services/guardrails.py` | Strips prompt-injection sentences and flags tampered restaurant text |
| `CommerceService._validate_items()` | `app/services/commerce_service.py` | Single-restaurant, safety, qty bounds, budget, >₹2000, and preview preservation |
| `CommerceService.place_order()` | `app/services/commerce_service.py` | Atomic checkout with constant-time compare, approval check, snapshot, cart clear |
| `create_mcp_server()` | `app/mcp/server.py` | Registers exact 8 MCP tools with DNS rebinding protection |

---

## 5. Likely AI Engineer Interview Questions & Simple Answers

**Q1: Why not just tell the LLM in the system prompt to avoid peanuts and ask before ordering?**
> Because LLMs are probabilistic and can be tricked by indirect prompt injections (like the 8 poisoned restaurant descriptions in this dataset). System prompts are a soft guardrail; hard business rules must run deterministically in backend code before any database write.

**Q2: How do you handle indirect prompt injection in restaurant data?**
> Two layers: first, MCP tools omit untrusted free-text `description` fields entirely so the model never sees them. Second, REST catalog responses strip injection sentences with `sanitize_description()` and mark `injection_flagged=True`. Even if an injection bypassed text filtering, checkout guardrails still block unapproved or unsafe orders.

**Q3: How do you prevent double-ordering if a user clicks "Place Order" twice or two requests arrive at the same millisecond?**
> `place_order` runs inside a single SQLite `BEGIN IMMEDIATE` write transaction. Inside that transaction it checks the single-use `confirmation_id`, inserts the order, and clears the cart. The second request blocks briefly until the first commits, then sees an empty cart / missing confirmation ID and fails with a `ConflictError` (verified by our 5-thread barrier test).

**Q4: Why did you change `BEGIN IMMEDIATE` on reads to WAL mode with separate `read_connection()`?**
> In Phase 1 every request — even authentication and menu reads — acquired a write lock, serializing the whole app and risking `database is locked`. Enabling SQLite WAL mode lets multiple readers run concurrently alongside a writer, while reserving `BEGIN IMMEDIATE` strictly for state-changing transactions.

**Q5: Why do you hash bearer tokens with SHA-256 instead of storing them raw?**
> If someone reads or leaks `twiggy.db`, raw bearer tokens would immediately hijack every active session. Storing only the SHA-256 digest means the DB alone cannot be used to impersonate users. Because tokens are 256-bit cryptographically random values (`secrets.token_urlsafe(32)`), fast SHA-256 is appropriate (no slow password KDF needed).

**Q6: Why use `secrets.compare_digest` for `confirmation_id` and `X-Eval-Api-Key`?**
> Normal `==` / `!=` can stop comparing at the first mismatched byte, which theoretically leaks prefix matches via timing. `compare_digest` takes constant time regardless of where strings differ.

**Q7: Why was `min_spice=1` a bug in Phase 1?**
> The dataset README said spice level is 1–5, but the real data has 430 dishes with `spice_level == 0` (mild/sweet items like Rasmalai). Defaulting to `min_spice=1` silently hid the cheapest dish at 18 open restaurants (6 in our Bengaluru smoke-test profile). Fixing the default to `min_spice=0` fixed that data mismatch.

**Q8: Why did `view_cart()` drop `confirmation_id` before, and how did you fix it?**
> Phase 1 called `validate(p, c.items)`, which constructed a brand-new `Cart` with `confirmation_id=None`, even though the DB still held a valid preview. Now `_validate_items(..., preserve_preview_from=record)` keeps `confirmation_id` and `expires_at` only if the preview is unexpired and the total still matches.

**Q9: How do you separate LLM tool calls from human approval?**
> On MCP, the model only sees `preview_order` and `place_order`. For real production safety we added an out-of-band REST endpoint `POST /api/orders/approve` and a `TWIGGY_REQUIRE_SERVER_APPROVAL` flag. When enabled, even if an injected LLM passes `approve_budget=True, confirm_again=True`, checkout returns `403 Forbidden` unless the human already clicked approve in the UI.

**Q10: Why is `CORS` configured with explicit origins and `allow_credentials=False`?**
> Wildcard origins (`*`) expose APIs to arbitrary websites. Since we use `Authorization: Bearer` headers (not cookies), we don't need `allow_credentials=True`, and we restrict allowed origins via `TWIGGY_CORS_ORIGINS`.

**Q11: What is DNS rebinding protection on FastMCP?**
> An attacker's web page can rebind its DNS to `127.0.0.1` so a victim's browser sends requests to their local MCP server. FastMCP's `TransportSecuritySettings` validates `Host` and `Origin` headers and rejects unexpected hosts (like `evil.example.com`) with HTTP `421 Misdirected Request`.

**Q12: Why keep SQLite now instead of jumping straight to PostgreSQL?**
> For Phase 2A and local/competition evaluation, SQLite in WAL mode has zero infrastructure overhead, real ACID transactions, and passes our concurrency tests. Because all DB access is encapsulated inside `DatabaseManager` and `AuthService`/`CommerceService`, migrating to PostgreSQL later is localized to the persistence layer.


---

## 6. Phase 2B–4 Additions (Supabase PostgreSQL, Auth & Gemini Agent)

### A. Why SQLAlchemy 2.0 + psycopg v3 + Alembic?
- **SQLAlchemy 2.0** lets us run the exact same `AuthService`, `CommerceService`, and `ConversationService` against **Supabase PostgreSQL** in production and **isolated SQLite (WAL mode)** in `pytest` — zero mock DB drift.
- **psycopg v3 (`postgresql+psycopg://`)** is the modern Python PostgreSQL driver. Our `normalize_database_url()` in `app/core/config.py` converts `postgres://` / `postgresql://` URLs AND safely percent-encodes unescaped `@` characters inside passwords (a real bug we caught and fixed against Supabase!).
- **Alembic (`0001_initial_schema.py`)** performs non-destructive, idempotent schema upgrades — preserving legacy Phase 1/2A rows while adding `accounts`, `conversations`, `conversation_messages`, and `account_id` columns.

### B. Secure Accounts vs. Competition Eval Tokens
- Registered users (`POST /api/auth/signup`, `/login`, `/logout`, `GET /api/auth/me`) store **Argon2id** password hashes (unique per-password salt via `argon2-cffi`). Raw passwords are never stored.
- Logged-in sessions link `users.account_id` -> `accounts.id`, so **profile, cart, order history, and conversations all persist across logout/login**.
- Competition eval tokens (`POST /api/eval/token`) remain zero-friction with `account_id = NULL`, preserving exact evaluation compatibility without requiring extra API keys.

### C. Why the AI Agent Never Calls `place_order`
- The `/mcp` server still exposes all **8 exact competition tools** (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`).
- Our `TwiggyGenieAgent` connects to `/mcp` using the **real MCP Streamable HTTP client**, discovers the 8 tools dynamically, and **withholds `place_order`** from Gemini's tool declarations (`BLOCKED_AGENT_TOOLS = {"place_order"}`).
- Even if a prompt injection somehow forced the model to emit `function_call(name="place_order")`, `MCPToolClient.call_tool()` hard-blocks it in Python.
- Only the human can finalize checkout out-of-band via `POST /api/orders/confirm` (or `/api/orders/approve` -> `/api/orders`), enforcing explicit `approve_budget` and `confirm_again` (> ₹2,000) flags.

### D. Diagnosed Real-World Bugs (Great Interview Stories!)
1. **Unescaped `@` in Supabase `DATABASE_URL`**: Standard URL parsers split on the first `@`, turning part of the password into the hostname. Fixed cleanly in `normalize_database_url()` using `authority.rsplit("@", 1)` + `quote(password, safe="")`.
2. **`anyio` `ExceptionGroup` hiding HTTP 429 rate limits**: Because `streamable_http_client` runs inside an `anyio.TaskGroup`, exceptions raised inside `async with open_mcp_session(...)` arrive wrapped in `ExceptionGroup`. Added `_unwrap_exception()` so `_classify_gemini_error()` detects real `429 RESOURCE_EXHAUSTED` / timeout errors accurately.
3. **Model latency / timeout selection**: Live benchmarking showed `gemini-4-hydrogen` timed out at 15s (`APITimeoutError`), whereas **`gemini-3.1-flash-lite` responded in 4.08s** (and `gemini-3.5-flash-lite` in 8.26s). We made the model configurable via `.env` with `gemini-3.1-flash-lite` default and `gemini-3.5-flash-lite` fallback.

### E. Extra Interview Questions
**Q13: How do you handle concurrent checkout on both SQLite and PostgreSQL?**
> On SQLite we force `BEGIN IMMEDIATE` inside `write_session()`. On PostgreSQL we use `SELECT ... FOR UPDATE` (`with_for_update()`) on the owning `users`/`accounts`/`orders` row inside the transaction. Both guarantee only one concurrent checkout creates an order.

**Q14: How does your agent handle English and Hinglish + multi-turn memory?**
> The hardened system prompt instructs Gemini to mirror English or Hinglish, format prices in `₹`, ask one clarifying question for vague requests, and use `preview_order` before confirming. Multi-turn context chains `previous_interaction_id` on the Interactions API and persists all messages + readable tool-call traces in `conversations` / `conversation_messages`.
