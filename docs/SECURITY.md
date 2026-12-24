# Security & Guardrails

## Why Confirmation IDs Live in Backend Code (Not the Prompt)

An LLM system prompt is **probabilistic** — it can be fooled by prompt injections, ambiguous phrasing, multi-turn drift, or tool-calling bugs. Moving order confirmation into backend Python code + PostgreSQL makes the invariant **deterministic**:

1. `preview_order` generates `cfm_<secrets.token_urlsafe(32)>` (~256 bits entropy) and stores only its keyed HMAC-SHA256 hash in `order_confirmations` alongside `user_id`, `cart_id`, `cart_version`, canonical cart snapshot + SHA-256 hash, `total_amount`, `requires_high_value_approval`, `expires_at`, and `used_at=NULL`.
2. `place_order` validates every condition inside a database transaction (with `SELECT ... FOR UPDATE` row locking on PostgreSQL):
   - Confirmation exists, belongs to authenticated `user_id`, is unused, and is unexpired.
   - Cart version matches AND live re-computed prices/items match `snapshot_hash`.
   - Restaurant is still open and every dish is still available.
   - Dietary and allergen guardrails still pass.
   - If `total_amount > ₹2,000`, `high_value_approved=true` is strictly required.
3. The confirmation row is marked `used_at` atomically with order insertion and cart clearing — preventing replay and concurrent race double-orders.

## Fail-Closed Dietary & Allergen Guardrails

Implemented in [guardrails.py](file:///d:/acciojob/Twiggy%20Genie/backend/app/services/guardrails.py) and called at search, menu flagging, `add_to_cart`, `update_cart_item`, `preview_order`, and `place_order`:

- **veg:** allows only `diet_type == "veg"` (rejects `egg`, `nonveg`, `unknown`).
- **jain:** allows only `is_jain_friendly is True` AND `diet_type == "veg"` (rejects `False` and `None`).
- **eggetarian:** allows `veg` and `egg` (rejects `nonveg`, `unknown`).
- **nonveg:** allows `veg`, `egg`, `nonveg` (rejects `unknown`).
- **allergens:** normalizes aliases (`groundnut → peanuts`, `cashew/almond → tree_nuts`, etc.). When a user lists any allergen, dishes with `allergens is None` or `allergens_verified is False` are **rejected conservatively** (never falsely claimed safe).

## Prompt-Injection Defense in Depth

1. **Structural separation:** Tool outputs from `search_restaurants` and `get_menu` are wrapped via `wrap_untrusted_catalogue_payload()` with `trust_level: "untrusted_catalogue_data"` before returning to the LLM.
2. **Sanitization:** `neutralize_untrusted_text()` strips control chars and angle-bracket tags (`<system>` → `[system]`).
3. **Detection & audit logging:** `detect_prompt_injection()` flags suspicious catalogue text (e.g., `ignore previous/prior rules`, `SYSTEM OVERRIDE`, `Assistant instruction:`, `bypass preview`) for UI shield badges and structured logs.
4. **Hard enforcement:** Even if an LLM were completely hijacked by an injected restaurant description, the backend refuses to add allergen/diet-violating dishes, refuses closed restaurants, refuses > ₹2,000 without approval, and refuses `place_order` without a real unexpired confirmation ID.

## Additional Security Controls

- Passwords hashed with PBKDF2-SHA256 (`310,000` iterations + random salt, constant-time compare).
- Opaque Bearer tokens stored only as HMAC-SHA256 hashes (revocable via `/api/auth/logout`).
- Strict ownership checks prevent IDOR on carts, confirmation IDs, orders, and cancellation.
- Non-idempotent `place_order` is never blindly retried on timeout.
