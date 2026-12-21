"""The gate of a webhook applies a few deliveries at once, and each delivery once even when its sender sends it again."""

import asyncio
from types import SimpleNamespace

import pytest

import services.webhook_delivery_gate as gate_module
from services.webhook_delivery_gate import WebhookDeliveryGate


def _gate(deliveries_applied_at_once: int = 3) -> WebhookDeliveryGate:
    return WebhookDeliveryGate(
        deliveries_applied_at_once=deliveries_applied_at_once, applied_delivery_memory_seconds=3600
    )


async def _should_apply(gate: WebhookDeliveryGate, delivery_id: str) -> bool:
    async with gate.wait_for_turn(delivery_id) as should_apply_delivery:
        return should_apply_delivery


def test_a_burst_of_deliveries_is_applied_a_few_at_a_time() -> None:
    gate: WebhookDeliveryGate = _gate(deliveries_applied_at_once=3)
    applying_now: int = 0
    most_applied_at_once: int = 0

    async def apply_delivery(delivery_id: str) -> None:
        nonlocal applying_now, most_applied_at_once
        async with gate.wait_for_turn(delivery_id):
            applying_now += 1
            most_applied_at_once = max(most_applied_at_once, applying_now)
            await asyncio.sleep(0.01)
            applying_now -= 1

    async def apply_burst() -> None:
        await asyncio.gather(*(apply_delivery(f"msg_{index}") for index in range(10)))

    asyncio.run(apply_burst())

    assert most_applied_at_once == 3


def test_a_delivery_sent_again_after_being_applied_is_not_applied_again() -> None:
    gate: WebhookDeliveryGate = _gate()

    assert asyncio.run(_should_apply(gate, "msg_1")) is True
    assert asyncio.run(_should_apply(gate, "msg_1")) is False
    assert asyncio.run(_should_apply(gate, "msg_2")) is True


def test_a_delivery_sent_again_while_being_applied_waits_for_it_then_is_not_applied() -> None:
    gate: WebhookDeliveryGate = _gate()
    outcomes: list[str] = []

    async def run_first_attempt(may_finish: asyncio.Event) -> None:
        async with gate.wait_for_turn("msg_1") as should_apply_delivery:
            outcomes.append(f"first applied={should_apply_delivery}")
            await may_finish.wait()
            outcomes.append("first finished")

    async def run_second_attempt() -> None:
        async with gate.wait_for_turn("msg_1") as should_apply_delivery:
            outcomes.append(f"second applied={should_apply_delivery}")

    async def run_both_attempts() -> None:
        may_finish: asyncio.Event = asyncio.Event()
        first: asyncio.Task[None] = asyncio.create_task(run_first_attempt(may_finish))
        await asyncio.sleep(0)
        second: asyncio.Task[None] = asyncio.create_task(run_second_attempt())
        await asyncio.sleep(0.01)
        assert outcomes == ["first applied=True"]
        may_finish.set()
        await asyncio.gather(first, second)

    asyncio.run(run_both_attempts())

    assert outcomes == ["first applied=True", "first finished", "second applied=False"]


def test_a_failed_delivery_is_applied_when_sent_again() -> None:
    gate: WebhookDeliveryGate = _gate()

    async def run_failing_attempt() -> None:
        async with gate.wait_for_turn("msg_1"):
            raise RuntimeError("database gone")

    with pytest.raises(RuntimeError):
        asyncio.run(run_failing_attempt())

    assert asyncio.run(_should_apply(gate, "msg_1")) is True


def test_a_delivery_without_id_is_applied_every_time() -> None:
    gate: WebhookDeliveryGate = _gate()

    assert asyncio.run(_should_apply(gate, "")) is True
    assert asyncio.run(_should_apply(gate, "")) is True


def test_an_applied_delivery_is_forgotten_once_its_memory_time_is_over(monkeypatch: pytest.MonkeyPatch) -> None:
    gate: WebhookDeliveryGate = _gate()
    clock_seconds: float = 1000.0

    def read_clock() -> float:
        return clock_seconds

    monkeypatch.setattr(gate_module, "time", SimpleNamespace(monotonic=read_clock))

    assert asyncio.run(_should_apply(gate, "msg_1")) is True
    clock_seconds += 3599
    assert asyncio.run(_should_apply(gate, "msg_1")) is False
    clock_seconds += 2
    assert asyncio.run(_should_apply(gate, "msg_1")) is True
