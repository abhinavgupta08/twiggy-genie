# Twiggy Genie — Order Food from Any AI Assistant, over MCP

Twiggy Genie is a full-stack food-ordering platform exposing a **Twiggy Commerce API**, an authenticated remote **Streamable HTTP MCP server at `/mcp`**, and **Genie**, a conversational web agent that uses the exact same 8 MCP tools via the official MCP Python SDK client.

> **Official Dataset Loaded:** Seeded from the official Accio `twiggy_genie_v1` challenge dataset in `datasets/official/` (**120 restaurants `R001`–`R120`, 3,000 dishes `D0001`–`D3000`, 40 intents `intents.json`**, 9 closed restaurants, and 8 embedded prompt-injection descriptions — all IDs preserved verbatim). Previous synthetic dev evals remain clearly labeled as `synthetic_dev` until re-run on `datasets/official/intents.json`.

---

## Architecture

```text
React Genie Frontend (Vite + TS + Tailwind)
        │  REST + SSE Streaming
        ▼
FastAPI Agent Orchestrator (/api/chat/stream)
        │  Structured tool calling (modular Gemini provider)
        ▼
Official MCP Python Client (Streamable HTTP + Bearer token)
        │  POST /mcp (exact path, no 307 redirect)
        ▼
Twiggy MCP Server (FastMCP, stateless Streamable HTTP, 8 tools)
        │  Shared Commerce & Guardrail Services
        ▼
PostgreSQL (Supabase) — SQLAlchemy 2.x + Alembic
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full Mermaid diagram and request flow.

---

## Technology Stack

- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS v4, Lucide Icons
- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.x, Alembic
- **Database:** PostgreSQL (Supabase-ready; `psycopg` v3)
- **MCP:** Official `mcp` Python SDK (`1.30.0`), Streamable HTTP transport at `/mcp`, Bearer authentication
- **AI Agent:** Modular `LLMProvider` interface with `GeminiProvider` (`google-genai` SDK)
- **Testing & Evals:** `pytest`, `pytest-asyncio`, live Uvicorn Streamable HTTP MCP tests, reproducible `evaluation/run_eval.py`

---

## The 8 Mandatory MCP Tools (`/mcp`)

1. `search_restaurants` — Filter by city, cuisine, diet, budget, rating, ETA (`prep + travel`), spice level, and open status.
2. `get_menu` — Retrieve dishes with dietary type, Jain flag, allergen verification, spice level, prep time, availability, and per-user safety flags.
3. `add_to_cart` — Add dish (qty 1–20) with server-side open-restaurant, stock, diet, and fail-closed allergen enforcement.
4. `view_cart` — Return items, live prices, subtotal, delivery fee, 5% GST, final total, and safety/budget warnings.
5. `preview_order` — Revalidate cart & generate a cryptographically secure, single-use, expiring `confirmation_id` bound to user + cart version + snapshot hash.
6. `place_order` — Atomically consume confirmation ID (row-locked on PostgreSQL) after verifying ownership, expiry, unchanged cart/prices, open restaurant, diet/allergens, and explicit `high_value_approved=true` above ₹2,000.
7. `track_order` — Retrieve order status (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) and history via persisted-timestamp simulator.
8. `cancel_order` — Cancel orders only when owned by caller and in a cancellable state (`PLACED`, `ACCEPTED`).

---

## Getting a Test Bearer Token (`POST /api/eval/token`)

For external MCP clients (MCP Inspector, Claude Desktop, Cursor) and automated graders:

```bash
curl -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'
```

Response:

```json
{"token":"twg_..."}
```

This creates a **real isolated user + profile** in the database and returns an opaque Bearer token (stored only as an HMAC-SHA256 digest in `auth_tokens`). Use it as:

```http
Authorization: Bearer twg_...
```

against both `/mcp` and `/api/*`. Full external client instructions: [docs/MCP_INTEGRATION.md](docs/MCP_INTEGRATION.md).

---

## Local Setup

### 1. Backend

```powershell
cd backend
# Create .env from ../.env.example and set DATABASE_URL, TOKEN_PEPPER, GEMINI_API_KEY
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe scripts\import_dataset.py `
  --restaurants ..\datasets\synthetic_dev\restaurants.json `
  --dishes ..\datasets\synthetic_dev\dishes.json `
  --source synthetic_dev
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

### 2. Frontend

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

Open `http://localhost:5173`.

---

## Environment Variables

Copy [.env.example](.env.example) to `backend/.env` (never commit secrets). Key variables:

- `DATABASE_URL` — PostgreSQL (Supabase) connection string
- `TOKEN_PEPPER` — Secret key for HMAC-SHA256 hashing of auth tokens and confirmation IDs
- `MCP_SERVER_URL` — `http://127.0.0.1:8000/mcp` locally, or `https://<backend>.onrender.com/mcp` in production
- `GEMINI_API_KEY` & `GEMINI_MODEL` — Gemini API credentials for the Genie chat agent
- `CONFIRMATION_EXPIRY_MINUTES` (default `10`), `HIGH_VALUE_ORDER_THRESHOLD_INR` (default `2000`), `ORDER_STAGE_INTERVAL_SECONDS` (default `20`)

---

## Tests & Evaluation Results

### Automated Tests (Actual Verified Run)

```powershell
cd backend
.\.venv\Scripts\pytest.exe -v
```

- Result: **16 passed in 8.14s** (unit guardrails, auth/signup/login/logout/eval-token, REST commerce & closed restaurants, all confirmation failure modes, > ₹2,000 approval gate, and live Uvicorn Streamable HTTP MCP test across all 8 tools).
- Note: When `TEST_DATABASE_URL` is unset, integration tests use an ephemeral isolated SQLite DB while production PostgreSQL row locking (`SELECT ... FOR UPDATE`) activates automatically on `postgresql` URLs.

### Evaluation Suite (`evaluation/run_eval.py`)

Re-run local MCP-contract evaluation (no LLM key needed):

```powershell
.\backend\.venv\Scripts\python.exe evaluation\run_local_mcp_eval.py
```

Re-run full LLM agent evaluation (against a live server with `GEMINI_API_KEY`):

```powershell
.\backend\.venv\Scripts\python.exe evaluation\run_eval.py --base-url http://127.0.0.1:8000 --mode llm --limit 40
```

#### Actual Measured Results — Official Dataset `llm` mode (`datasets/official/intents.json`, `gemini-3.5-flash-lite` over `/mcp`)

| Metric | Measured Result (`report_official_llm.json`) |
|---|---|
| Dataset | **Official `twiggy_genie_v1`** (`R001`–`R120`, `D0001`–`D3000`, `intents.json`) |
| Intents executed | 25 |
| Successful tasks | **25** |
| Task success rate | **100.0%** |
| Constraint violations | **0** |
| Average MCP tool calls | **3.28** |
| Average latency | **13,264.5 ms** *(includes free-tier `429` backoff & multi-tool turns)* |
| Total input / output tokens | **392,556 / 4,216** |
| Model cost (USD) | unavailable (`LLM_*_COST_PER_1M_USD` unset) |

#### Prior Iteration — `synthetic_dev` Dataset `llm` mode (Before vs After `429`/loop fix)

| Metric | Before Fix (`report_llm_before_fix.json`) | After Fix (`synthetic_dev`) |
|---|---|---|
| Intents executed | 25 | 25 |
| Successful tasks | 10 (40.0%) | **25 (100.0%)** |
| Constraint violations | 0 | **0** |
| Average MCP tool calls | 1.32 | **2.16** |
| Average latency | 4776.5 ms | **10671.3 ms** |
| Total input / output tokens | 138,880 / 2,875 | **244,733 / 3,935** |
| Model cost (USD) | unavailable | unavailable |

*Fix applied between runs:* added `429`/`RESOURCE_EXHAUSTED` exponential backoff (`10s → 20s → 30s`), unwrapped `ExceptionGroup` root causes in SSE errors, capped redundant search loops in `prompts.py`, and added `--delay-seconds 3` pacing.

#### Actual Measured Results — `mcp-contract` mode (real Streamable HTTP `/mcp`, `synthetic_dev`)

| Metric | Measured Result |
|---|---|
| Intents loaded | 40 |
| Intents executed | 38 (2 ambiguous intents skipped — require `--mode llm`) |
| Successful tasks | 38 |
| Task success rate | 100.0% |
| Constraint violations | 0 |
| Average MCP tool calls | 3.03 |
| Average latency | 420.1 ms |
| Model cost (USD) | unavailable (`mcp-contract` mode does not call an LLM) |

Full breakdown & genuine issue fixes: [docs/EVALUATION.md](docs/EVALUATION.md), [evaluation/latest_report.md](evaluation/latest_report.md).

> **Pending Live Submission:** Update `CORS_ORIGINS` and `MCP_SERVER_URL` on Render, verify public MCP Inspector connection, and rotate credentials if previously shown in screenshots.

---

## Live Deployment URLs

- **GitHub Repository:** https://github.com/abhinavgupta08/twiggy-genie
- **Frontend (Vercel):** https://twiggy-genie-gamma-rosy.vercel.app
- **Backend API (Render):** https://twiggy-genie-nrop.onrender.com
- **Remote MCP Endpoint (Streamable HTTP):** `https://twiggy-genie-nrop.onrender.com/mcp`
- **Health Check:** https://twiggy-genie-nrop.onrender.com/api/health
- **Eval Token Contract:** `POST https://twiggy-genie-nrop.onrender.com/api/eval/token`

### Live Verification Results (Tested Against Render + Supabase PostgreSQL)

- `GET /api/health` → `200` (`database: "ok"`, `llm_configured: true`)
- `POST /mcp` (unauthenticated) → `401`
- `POST /api/eval/token` → `201`
- `list_tools` → exact 8 tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`)
- `get_menu("R001")` → contains `D0001`
- Allergen trap (`D0023` peanut) → blocked (`is_error=True`)
- Closed restaurant (`R013`) → blocked (`is_error=True`)
- Full flow (`add_to_cart` → `view_cart` → fake `place_order` blocked → `preview_order` → `place_order` → replay blocked → `track_order` → cross-user `track_order` blocked → `cancel_order`) → **passed**

---

## Feature Status

| Area | Status | Notes |
|---|---|---|
| M1 Auth, profile, multiple addresses, isolation | ✅ Done | Signup/login/logout, `POST /api/eval/token`, multi-address CRUD |
| M2 Commerce API, ETA, closed rules, lifecycle | ✅ Done | Haversine ETA, `R013` closed rejection, persisted-timestamp simulator |
| M3 Remote MCP Server (`/mcp`, 8 exact tools) | ✅ Done | Official `mcp 1.30.0`, stateless Streamable HTTP, Bearer auth, live on Render |
| M4 Genie Agent (multi-turn, chat history, confirm) | ✅ Done | Uses real MCP client, non-destructive multi-chat history, explicit approval |
| M5 Code-level guardrails & injection defense | ✅ Done | Diet, fail-closed allergens, `> ₹2,000` check, `8/8` official injections flagged |
| M6 Reproducible eval script + results | ✅ Done | `25/25` (`100%`, `0` violations) on official `datasets/official/intents.json` |
| G1 Streaming + optional tool-call trace | ✅ Done | Hidden behind subtle "Show details" toggle for clean UX |
| G2 Preference memory from past orders | ✅ Done | Stores preferred cuisines & restaurants per user |
| G3 Live order tracking (SSE) | ✅ Done | Updates Live Order Tracker card via `/api/orders/{id}/stream` |
| Extra polish | ✅ Done | Clean Markdown bubbles, Order History modal, Profile editor, simulated payment selector (`COD`/`UPI`/`Card`) |
| Bonus (voice, Hinglish, group orders, weather) | ⏳ Not built | Intentionally deferred to focus on mandatory reliability & security |

---

## AI Usage Log

- **Development Assistant:** Built with Google Antigravity (`Gemini Helium`) for phased scaffolding, FastAPI/SQLAlchemy/MCP SDK integration, React UI components, test authoring, and documentation — reviewed, tested locally, and verified live against Supabase + Render + Vercel.
- **Runtime Model:** `gemini-3.5-flash-lite` via the official `google-genai` SDK behind a modular `LLMProvider` interface (`backend/app/agent/llm_provider.py`).
- **Key human/engineering catches resolved during verification:** `gemini-2.5-flash` 404 → `gemini-3.5-flash-lite`, Gemini 3.x `thought_signature` preservation, `429` exponential backoff + `ExceptionGroup` unwrapping, PostgreSQL `FOR UPDATE` on `LEFT OUTER JOIN` fix (`4bde382`), Starlette `/mcp` 307 redirect fix, and official dataset schema & `8/8` prompt-injection alignment.

---

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — System design, data model, ETA & simulator design
- [docs/MCP_INTEGRATION.md](docs/MCP_INTEGRATION.md) — MCP Inspector / Claude Desktop / Cursor setup & tool contract
- [docs/SECURITY.md](docs/SECURITY.md) — Confirmation IDs, guardrails, prompt injection defense
- [docs/EVALUATION.md](docs/EVALUATION.md) — Eval methodology, actual metrics, failure/bug fixes
- [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md) — 20-minute walkthrough script & likely Q&A
