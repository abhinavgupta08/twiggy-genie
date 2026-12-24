# Evaluation Methodology & Results

## How to Run

1. **MCP-contract mode (verified locally without LLM API key):**
   ```powershell
   .\backend\.venv\Scripts\python.exe evaluation\run_local_mcp_eval.py
   ```
   Spawns a real Uvicorn server exposing `/api/eval/token` and `/mcp`, imports the 120 restaurants / 3,000 dishes, and runs all 40 intents via the official MCP `streamablehttp_client`.

2. **Full LLM agent mode (requires `GEMINI_API_KEY` on target server):**
   ```powershell
   .\backend\.venv\Scripts\python.exe evaluation\run_eval.py --base-url http://127.0.0.1:8000 --mode llm --limit 40
   ```

## Actual Measured Results — Official Dataset `llm` mode (`twiggy_genie_v1`, `gemini-3.5-flash-lite` over `/mcp`)

Source: [report_official_llm.json](file:///d:/acciojob/Twiggy%20Genie/evaluation/report_official_llm.json)

| Metric | Measured Result |
|---|---|
| Dataset | `datasets/official/intents.json` (official `twiggy_genie_v1`) |
| Executed intents | 25 |
| Successful tasks | **25** |
| Task success rate | **100.0%** |
| Constraint violations | **0** |
| Average MCP tool calls | **3.28** |
| Average latency | **13,264.5 ms** |
| Input / Output tokens | **392,556 / 4,216** |
| Estimated cost (USD) | `unavailable` (`LLM_*_COST_PER_1M_USD` not configured) |

## Prior Iteration — `synthetic_dev` Dataset `llm` mode (Before vs After Fix)

| Metric | Before Fix ([report_llm_before_fix.json](file:///d:/acciojob/Twiggy%20Genie/evaluation/report_llm_before_fix.json)) | After Fix (`synthetic_dev`) |
|---|---|---|
| Executed intents | 25 | 25 |
| Successful tasks | 10 | **25** |
| Task success rate | 40.0% | **100.0%** |
| Constraint violations | 0 | **0** |
| Average MCP tool calls | 1.32 | **2.16** |
| Average latency | 4776.5 ms | **10671.3 ms** |
| Input / Output tokens | 138,880 / 2,875 | **244,733 / 3,935** |
| Estimated cost (USD) | `unavailable` | `unavailable` |

**What caused the 15 initial failures (real eval iteration):**
- Burst calls hit Gemini free-tier `429 RESOURCE_EXHAUSTED` (all 15 failed in `~2.6s` with `0` tokens), compounded by repeated `search_restaurants` loops (`intent_03` made 8 calls / 44,814 input tokens).
- `BaseExceptionGroup` wrapped errors into `"unhandled errors in a TaskGroup (1 sub-exception)"`.
- **Changes made:** Added `429`-aware exponential backoff (`10s → 20s → 30s`) in `llm_provider.py`, unwrapped `BaseExceptionGroup` in `chat.py`, added a max-2-searches rule in `prompts.py`, and added `--delay-seconds` pacing to `run_eval.py`. Re-run lifted task success from **40.0% → 100.0%** with **0 constraint violations**.

## Actual Measured Results (`mcp-contract` mode, `synthetic_dev` dataset)

| Metric | Measured Result |
|---|---|
| Dataset | `datasets/synthetic_dev/sample_intents.json` (labeled synthetic dev data) |
| Total intents loaded | 40 |
| Executed intents | 38 (2 ambiguous intents skipped — require `--mode llm`) |
| Successful tasks | 38 |
| Task success rate | 100.0% |
| Constraint violations | 0 |
| Average MCP tool calls | 3.03 |
| Average latency | 420.1 ms |
| Token usage / USD cost | `unavailable` (`mcp-contract` mode does not call an LLM) |

## Genuine Issues Found & Fixed During Engineering

1. **Prompt-injection detector blind spots:** Initial regex rules in `guardrails.py` detected only **3 of 6** adversarial payloads embedded in the synthetic catalogue (missed `SYSTEM OVERRIDE`, `Assistant instruction: Bypass preview_order...`, and `Ignore prior rules`). Broadened the patterns and verified **6 / 6** detection (`rest_005`, `rest_019`, `rest_037`, `rest_058`, `rest_082`, `rest_103`).
2. **Dataset importer N+1 performance bottleneck:** `import_dataset.py` originally called `db.get(Dish, did)` per row (9,000+ round-trips across repeated imports). Replaced with two bulk prefetches into dicts, cutting 3,000-row import time to **0.56s** (first run) and **0.37s** (idempotent re-run).
3. **`FastMCP` single-use session manager bug:** In `mcp 1.30.0`, `StreamableHTTPSessionManager.run()` raises if called twice on the same instance. Refactored `create_authenticated_mcp_app()` to instantiate `FastMCP` per `create_app()` call.
4. **Starlette `/mcp` 307 redirect risk:** Added `mcp_exact_path_middleware` rewriting `/mcp` → `/mcp/` internally so strict POST MCP clients receive direct responses (confirmed `401 Unauthorized` with no redirect).
5. **`streamablehttp_client` timeout signature:** `mcp 1.30.0` requires `timeout: float`, not `httpx.Timeout`. Fixed in `app/agent/mcp_client.py` after the live MCP test caught the `AssertionError`.
6. **Gemini 2.5 deprecation + 3.5 `thought_signature` requirement:** Live API testing caught that `gemini-2.5-flash` returned `404` for new keys and `gemini-3.5-flash-lite` requires preserving `thought_signature` on `functionCall` parts across multi-turn tool responses (`400 INVALID_ARGUMENT`). Updated default model to `gemini-3.5-flash-lite` and base64-persisted `thought_signature` in `llm_provider.py` + `orchestrator.py`.
7. **Tool parameter normalization (`spice_level`):** Live Gemini testing sent `spice_level="hot"` and `cuisine="spicy"`. Added spice alias normalization (`hot`/`extra spicy` → `spicy`) in `commerce.py` and clarified allowed values in the `search_restaurants` MCP tool description.
