# Architecture — Twiggy Genie

## System Overview

```mermaid
flowchart TD
    UI["React Genie Web App\n(TypeScript + Vite + Tailwind)\nVercel"]
    API["FastAPI Backend + Agent Orchestrator\nRender"]
    LLM["Modular LLM Provider\nGeminiProvider (google-genai)"]
    MCPC["Official MCP Python Client\n(streamablehttp_client + Bearer)"]
    MCPS["Twiggy MCP Server (/mcp)\nFastMCP stateless Streamable HTTP"]
    EXT["External MCP Clients\n(MCP Inspector, Claude Desktop, Cursor)"]
    SVC["Shared Commerce & Guardrail Services\n(guardrails, confirmation, eta, commerce, simulator)"]
    DB["PostgreSQL (Supabase)\nSQLAlchemy 2.x + Alembic"]

    UI -->|"REST (/api/*) + SSE (/api/chat/stream, /api/orders/:id/stream)"| API
    API --> LLM
    LLM -->|"Structured tool calls"| API
    API -->|"Per-user Bearer token"| MCPC
    MCPC -->|"Streamable HTTP /mcp"| MCPS
    EXT -->|"Streamable HTTP + Bearer /mcp"| MCPS
    API -->|"REST endpoints"| SVC
    MCPS -->|"Exact 8 tools"| SVC
    SVC --> DB
```

## Key Architectural Guarantees

1. **No MCP bypass:** The Genie agent (`backend/app/agent/orchestrator.py`) exclusively calls tools discovered over Streamable HTTP via `TwiggyMCPClient` (`/mcp`). It never imports `app.services.commerce`.
2. **Single source of truth:** Both REST (`/api/*`) and MCP (`/mcp`) delegate to `backend/app/services/commerce.py`.
3. **Exact `/mcp` path without 307 redirects:** A lightweight Starlette middleware rewrites `/mcp` → `/mcp/` internally so strict POST MCP clients never hit a 307 redirect.
4. **Per-user isolation at transport and service layers:** `MCPBearerAuthMiddleware` validates the Bearer token against HMAC-SHA256 hashes in `auth_tokens` and binds `user_id` into a per-request `ContextVar`. Tool schemas never accept `user_id`.
5. **Persisted-timestamp order simulator:** Instead of fragile in-memory counters or frontend timers, `compute_due_transitions()` derives stage progression (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) from persisted `placed_at`. Both a lightweight background loop and `track_order()` reconcile due stages into `order_status_history`.
6. **ETA calculation:** Uses Haversine distance (`× 1.3` road factor at 20 km/h + 5 min dispatch buffer) when both user and restaurant coordinates exist, and falls back to a clearly labeled deterministic estimate (`eta_method: "deterministic_fallback"`) otherwise.

## Database Tables

| Table | Purpose |
|---|---|
| `users` | Account identity (`is_eval_user` marks `/api/eval/token` users) |
| `user_profiles` | Diet (`veg`/`jain`/`eggetarian`/`nonveg`), allergens, city, budget, G2 preference memory |
| `addresses` | Delivery addresses with optional coordinates |
| `auth_tokens` | HMAC-SHA256 digests of opaque Bearer tokens, expiry, revocation |
| `restaurants` | Catalogue records (preserving IDs, `data_source`, `is_open`) |
| `dishes` | Menu items (`diet_type`, nullable `is_jain_friendly`, nullable `allergens`, `allergens_verified`) |
| `carts` / `cart_items` | One cart per user with monotonic `version` counter |
| `order_confirmations` | Hashed confirmation IDs, canonical cart snapshot + hash, expiry, `used_at`, high-value flag |
| `orders` / `order_items` / `order_status_history` | Placed orders and immutable lifecycle audit trail |
| `conversation_sessions` | Multi-turn chat messages, explicit `AgentState`, pending confirmation metadata |
| `evaluation_runs` | Persisted evaluation run summaries |

## Key Engineering Trade-Offs

| Decision | Chosen Approach | Trade-Off & Rationale |
|---|---|---|
| MCP transport mode | `stateless_http=True` at exact `/mcp` | Eliminates sticky-session failures across Render restarts and concurrent graders; small per-request overhead is negligible vs LLM latency. |
| Confirmation security | Backend DB hashed single-use ID + `cart_version` + snapshot hash + row lock | Slightly more DB logic than prompt instructions, but guarantees deterministic safety even under prompt injection or replay attacks. |
| Order status simulator | Persisted `placed_at` elapsed-time reconciliation + lightweight background loop | Avoids Redis/Celery operational complexity while surviving free-tier host sleeps and restarts without freezing orders. |
| Auth tokens | DB-backed opaque tokens (HMAC-SHA256 hashed) | One DB lookup per request, but enables instant logout revocation and zero JWT secret-rotation headaches for `/api/eval/token`. |
| Password hashing | Stdlib PBKDF2-SHA256 (310k iterations) | Slightly slower than Argon2 native C extensions, but zero wheel compilation issues on Windows or slim Linux containers. |
| PostgreSQL row locking | `SELECT ... FROM carts ... FOR UPDATE` without `joinedload` | Prevents PostgreSQL's `FOR UPDATE cannot be applied to the nullable side of an outer join` error while keeping atomic concurrency safety. |
| Frontend tool trace UX | Hidden by default behind a **"Show details"** toggle | Everyday users get a clean food-app chat without JSON clutter; evaluators can reveal full MCP traces in one click. |
| Payment selector | Simulated (`COD` / `UPI_DEMO` / `CARD_DEMO`) in web UI only | Adds realistic checkout polish without collecting real payment details or breaking the grader's `/mcp` `place_order(confirmation_id)` contract. |
