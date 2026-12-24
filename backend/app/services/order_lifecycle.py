"""Order lifecycle state machine and backend-driven stage progression rules."""

from datetime import datetime, timedelta, timezone
from typing import List, Tuple

ORDER_PROGRESSION: List[str] = [
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
]

ALL_ORDER_STATUSES = set(ORDER_PROGRESSION) | {"CANCELLED"}


def next_status(current_status: str) -> str | None:
    status = current_status.upper()
    if status not in ORDER_PROGRESSION:
        return None
    idx = ORDER_PROGRESSION.index(status)
    if idx + 1 < len(ORDER_PROGRESSION):
        return ORDER_PROGRESSION[idx + 1]
    return None


def can_cancel(current_status: str, cancellable_statuses: set[str]) -> bool:
    return current_status.upper() in {s.upper() for s in cancellable_statuses}


def compute_due_transitions(
    *,
    current_status: str,
    placed_at: datetime,
    stage_interval_seconds: int,
    now: datetime | None = None,
) -> List[Tuple[str, datetime]]:
    """Compute all lifecycle stages due as of `now` from persisted `placed_at`.

    Using elapsed time anchored at `placed_at` guarantees deterministic order
    progression across backend restarts and sleeping free-tier hosts—never
    relying on frontend timers or fragile in-memory counters.
    """
    status = current_status.upper()
    if status not in ORDER_PROGRESSION or status == "DELIVERED":
        return []

    current_time = now or datetime.now(timezone.utc)
    if placed_at.tzinfo is None:
        placed_at = placed_at.replace(tzinfo=timezone.utc)

    interval = max(1, int(stage_interval_seconds))
    elapsed = (current_time - placed_at).total_seconds()
    target_idx = min(len(ORDER_PROGRESSION) - 1, max(0, int(elapsed // interval)))
    cur_idx = ORDER_PROGRESSION.index(status)

    transitions: List[Tuple[str, datetime]] = []
    for idx in range(cur_idx + 1, target_idx + 1):
        ts = placed_at + timedelta(seconds=idx * interval)
        transitions.append((ORDER_PROGRESSION[idx], ts))
    return transitions
