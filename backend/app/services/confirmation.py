"""Pure cryptographic helpers for two-step order confirmation IDs."""

import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List


def generate_confirmation_id() -> str:
    """Cryptographically secure, unguessable confirmation token returned by preview_order."""
    return f"cfm_{secrets.token_urlsafe(32)}"


def hash_confirmation_id(confirmation_id: str, pepper: str) -> str:
    """Store only keyed SHA-256 hash of confirmation IDs in the database."""
    return hmac.new(
        pepper.encode("utf-8"),
        confirmation_id.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def confirmation_expiry(minutes: int) -> datetime:
    return datetime.now(timezone.utc) + timedelta(minutes=minutes)


def _normalize_money(value: Any) -> str:
    return f"{Decimal(str(value)).quantize(Decimal('0.01'))}"


def canonical_cart_snapshot(
    *,
    restaurant_id: str,
    items: List[Dict[str, Any]],
    subtotal: Any,
    delivery_fee: Any,
    taxes: Any,
    total_amount: Any,
) -> Dict[str, Any]:
    """Build a deterministic snapshot bound to the confirmation record."""
    normalized_items = sorted(
        [
            {
                "dish_id": str(item["dish_id"]),
                "quantity": int(item["quantity"]),
                "unit_price": _normalize_money(item["unit_price"]),
            }
            for item in items
        ],
        key=lambda x: x["dish_id"],
    )
    return {
        "restaurant_id": str(restaurant_id),
        "items": normalized_items,
        "subtotal": _normalize_money(subtotal),
        "delivery_fee": _normalize_money(delivery_fee),
        "taxes": _normalize_money(taxes),
        "total_amount": _normalize_money(total_amount),
    }


def hash_cart_snapshot(snapshot: Dict[str, Any]) -> str:
    serialized = json.dumps(snapshot, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def is_expired(expires_at: datetime, now: datetime | None = None) -> bool:
    current = now or datetime.now(timezone.utc)
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return current >= expires_at
