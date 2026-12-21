"""In-memory gate of an incoming webhook: a few deliveries applied at once, and each delivery applied once."""

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager


class WebhookDeliveryGate:
    """
    Lets the deliveries of a webhook through a few at a time, and each one once even when its sender sends it again
    under the same id.
    """

    def __init__(self, *, deliveries_applied_at_once: int, applied_delivery_memory_seconds: int) -> None:
        self._slots: asyncio.Semaphore = asyncio.Semaphore(deliveries_applied_at_once)
        self._applied_delivery_memory_seconds: int = applied_delivery_memory_seconds
        self._applied_at_by_delivery_id: dict[str, float] = {}
        self._deliveries_being_applied: dict[str, asyncio.Event] = {}

    @asynccontextmanager
    async def wait_for_turn(self, delivery_id: str) -> AsyncIterator[bool]:
        """
        Wait for a delivery's turn: first for the same delivery if it is being applied, then for a free slot.

        The delivery is remembered once the block ends without raising. When the block raises, the sender's next
        attempt is applied.

        Args:
            delivery_id: The sender's id of the delivery, the same on every attempt (Svix ``svix-id``). An empty id is
                never remembered.

        Yields:
            True when the block must apply the delivery, False when it was already applied.
        """
        if not delivery_id:
            async with self._slots:
                yield True
            return

        while delivery_id in self._deliveries_being_applied:
            await self._deliveries_being_applied[delivery_id].wait()
        self._forget_old_deliveries()
        if delivery_id in self._applied_at_by_delivery_id:
            yield False
            return

        attempt_finished: asyncio.Event = asyncio.Event()
        self._deliveries_being_applied[delivery_id] = attempt_finished
        try:
            async with self._slots:
                yield True
            self._applied_at_by_delivery_id[delivery_id] = time.monotonic()
        finally:
            del self._deliveries_being_applied[delivery_id]
            attempt_finished.set()

    def _forget_old_deliveries(self) -> None:
        """Forget the deliveries applied longer ago than the memory time."""
        now: float = time.monotonic()
        self._applied_at_by_delivery_id = {
            delivery_id: applied_at
            for delivery_id, applied_at in self._applied_at_by_delivery_id.items()
            if now - applied_at < self._applied_delivery_memory_seconds
        }
