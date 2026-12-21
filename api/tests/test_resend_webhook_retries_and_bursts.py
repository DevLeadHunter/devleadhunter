"""A burst of Resend events is applied a few at a time, and an event Resend sends again is applied once."""

import asyncio
import json
from datetime import datetime
from typing import Any

import pytest
from sqlalchemy.orm import Session

from api.v1.routes import webhooks
from models.email_log import EmailLog
from services.webhook_delivery_gate import WebhookDeliveryGate

_RECIPIENT = "contact@jardins-guillot.test"
_DELIVERED_AT = datetime(2026, 12, 21, 15, 45, 58)


class _ResendRequest:
    """Stand-in for the incoming HTTP request: only its raw body is read."""

    def __init__(self, event_type: str, email_log_id: int, created_at: str) -> None:
        data: dict[str, Any] = {
            "email_id": "resend-message-1",
            "tags": {"email_log_id": str(email_log_id)},
            "to": [_RECIPIENT],
            "created_at": created_at,
        }
        self._body: bytes = json.dumps({"type": event_type, "data": data}).encode()

    async def body(self) -> bytes:
        return self._body


@pytest.fixture(autouse=True)
def fresh_delivery_gate(monkeypatch: pytest.MonkeyPatch) -> WebhookDeliveryGate:
    """A gate that remembers no delivery of another test."""
    gate: WebhookDeliveryGate = WebhookDeliveryGate(
        deliveries_applied_at_once=webhooks._RESEND_EVENTS_APPLIED_AT_ONCE,
        applied_delivery_memory_seconds=webhooks._RESEND_RETRIES_DURATION_SECONDS,
    )
    monkeypatch.setattr(webhooks, "_resend_delivery_gate", gate)
    return gate


@pytest.fixture
def notified_email_events(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The webhook with its signature check, funnel capture and notification stubbed; returns the notified events."""
    notified: list[str] = []

    async def no_capture(**_properties: Any) -> None:
        return None

    async def record_notification(_db: Session, *, event_name: str, **_details: Any) -> None:
        notified.append(event_name)

    monkeypatch.setattr(webhooks, "_verify_signature", lambda *_args: True)
    monkeypatch.setattr(webhooks.posthog_service, "capture", no_capture)
    monkeypatch.setattr(webhooks.notification_service, "notify_email_event", record_notification)
    return notified


def _delivered_email(db: Session) -> EmailLog:
    email_log = EmailLog(
        user_id=1,
        recipient_email=_RECIPIENT,
        subject="Votre site",
        body_html="<p>Votre site</p>",
        provider="resend",
        status="delivered",
        sent_at=_DELIVERED_AT,
        delivered_at=_DELIVERED_AT,
    )
    db.add(email_log)
    db.commit()
    return email_log


def _receive(db: Session, event_type: str, email_log: EmailLog, svix_id: str, created_at: str) -> None:
    asyncio.run(
        webhooks.resend_webhook(
            _ResendRequest(event_type, email_log.id, created_at),
            svix_id=svix_id,
            svix_timestamp="",
            svix_signature="",
            db=db,
        )
    )


def test_an_open_resent_by_resend_neither_counts_nor_notifies_twice(
    db: Session, notified_email_events: list[str]
) -> None:
    email_log: EmailLog = _delivered_email(db)

    _receive(db, "email.opened", email_log, "msg_open_1", "2026-12-21T16:30:00.000Z")
    _receive(db, "email.opened", email_log, "msg_open_1", "2026-12-21T16:30:00.000Z")

    db.refresh(email_log)
    assert email_log.open_count == 1
    assert notified_email_events == ["email_opened"]


def test_a_second_open_of_the_email_still_counts(db: Session, notified_email_events: list[str]) -> None:
    email_log: EmailLog = _delivered_email(db)

    _receive(db, "email.opened", email_log, "msg_open_1", "2026-12-21T16:30:00.000Z")
    _receive(db, "email.opened", email_log, "msg_open_2", "2026-12-21T18:05:00.000Z")

    db.refresh(email_log)
    assert email_log.open_count == 2
    assert notified_email_events == ["email_opened", "email_opened"]


def test_a_failed_event_is_applied_when_resend_sends_it_again(
    db: Session, notified_email_events: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    email_log: EmailLog = _delivered_email(db)
    attempts: list[str] = []

    async def fail_on_first_attempt(_db: Session, payload: dict[str, Any], _data: dict[str, Any]) -> None:
        attempts.append(payload["type"])
        if len(attempts) == 1:
            raise RuntimeError("Lost connection to MySQL server")

    monkeypatch.setattr(webhooks, "_apply_resend_event", fail_on_first_attempt)
    with pytest.raises(RuntimeError):
        _receive(db, "email.clicked", email_log, "msg_click_1", "2026-12-21T16:31:00.000Z")
    _receive(db, "email.clicked", email_log, "msg_click_1", "2026-12-21T16:31:00.000Z")

    assert attempts == ["email.clicked", "email.clicked"]


def test_an_event_waits_for_its_turn_without_holding_a_database_connection(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    email_log: EmailLog = _delivered_email(db)
    transaction_open_when_applied: list[bool] = []

    async def record_transaction_state(session: Session, _payload: dict[str, Any], _data: dict[str, Any]) -> None:
        transaction_open_when_applied.append(session.in_transaction())

    monkeypatch.setattr(webhooks, "_verify_signature", lambda *_args: True)
    monkeypatch.setattr(webhooks, "_apply_resend_event", record_transaction_state)

    _receive(db, "email.clicked", email_log, "msg_click_1", "2026-12-21T16:31:00.000Z")

    assert transaction_open_when_applied == [False]


def test_a_burst_of_resend_events_is_applied_three_at_a_time(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    applying_now: int = 0
    most_applied_at_once: int = 0
    applied_deliveries: list[str] = []

    async def apply_slowly(_db: Session, payload: dict[str, Any], _data: dict[str, Any]) -> None:
        nonlocal applying_now, most_applied_at_once
        applying_now += 1
        most_applied_at_once = max(most_applied_at_once, applying_now)
        await asyncio.sleep(0.01)
        applying_now -= 1
        applied_deliveries.append(payload["type"])

    monkeypatch.setattr(webhooks, "_webhook_secrets_for_payload", lambda *_args: [])
    monkeypatch.setattr(webhooks, "_apply_resend_event", apply_slowly)

    async def receive_burst() -> None:
        await asyncio.gather(
            *(
                webhooks.resend_webhook(
                    _ResendRequest("email.delivered", index, "2026-12-21T15:46:04.000Z"),
                    svix_id=f"msg_{index}",
                    svix_timestamp="",
                    svix_signature="",
                    db=db,
                )
                for index in range(12)
            )
        )

    asyncio.run(receive_burst())

    assert most_applied_at_once == 3
    assert len(applied_deliveries) == 12
