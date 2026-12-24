"""Backend-driven background order-status simulator loop.

Runs alongside FastAPI lifespan to persist stage transitions into PostgreSQL.
Because `reconcile_order_status` computes stages from persisted `placed_at`,
the lifecycle stays accurate even across restarts or sleeping free-tier hosts.
"""

import asyncio
import logging

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.core.config import Settings
from app.database.session import get_session_factory
from app.models.commerce import Order
from app.services.commerce import reconcile_order_status

logger = logging.getLogger(__name__)


async def run_order_simulator_loop(settings: Settings, stop_event: asyncio.Event) -> None:
    tick_seconds = max(2, min(10, settings.order_stage_interval_seconds // 2 or 2))
    while not stop_event.is_set():
        try:
            session_factory = get_session_factory()
            with session_factory() as db:
                active = list(
                    db.scalars(
                        select(Order)
                        .options(joinedload(Order.history))
                        .where(Order.status.notin_(["DELIVERED", "CANCELLED"]))
                    )
                    .unique()
                    .all()
                )
                for order in active:
                    reconcile_order_status(db, order, settings)
        except Exception as exc:
            logger.debug("Order simulator tick skipped: %s", exc)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=tick_seconds)
        except asyncio.TimeoutError:
            pass
