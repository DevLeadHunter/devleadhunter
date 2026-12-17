"""
Resend sends each event of an email for one recipient, named in ``to``: the events of the hidden copy sent to the
owner's inbox leave the recipient's email as it was, while the recipient's own events are applied.
"""

import asyncio
import json
from datetime import datetime
from typing import Any

import pytest
from sqlalchemy.orm import Session

from api.v1.routes import webhooks
from models.email_log import EmailLog

_RECIPIENT = "contact@jardins-guillot.test"
_HIDDEN_COPY = "leo@envoi.example.test"
_DELIVERED_AT = datetime(2026, 12, 17, 9, 0, 12)


class _ResendRequest:
    """Stand-in for the incoming HTTP request: only its raw body is read."""

    def __init__(self, event_type: str, email_log_id: int, to: object) -> None:
        data: dict[str, Any] = {"email_id": "resend-message-1", "tags": {"email_log_id": str(email_log_id)}}
        if to is not None:
            data["to"] = to
        self._body: bytes = json.dumps({"type": event_type, "data": data}).encode()

    async def body(self) -> bytes:
        return self._body


def _delivered_email(db: Session, recipient_email: str = _RECIPIENT) -> EmailLog:
    email_log = EmailLog(
        user_id=1,
        recipient_email=recipient_email,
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


def _receive(db: Session, event_type: str, email_log: EmailLog, to: object) -> None:
    asyncio.run(
        webhooks.resend_webhook(
            _ResendRequest(event_type, email_log.id, to), svix_id="", svix_timestamp="", svix_signature="", db=db
        )
    )


@pytest.mark.parametrize("to", [[_HIDDEN_COPY], _HIDDEN_COPY])
@pytest.mark.parametrize("event_type", ["email.clicked", "email.bounced", "email.failed", "email.opened"])
def test_an_event_of_the_hidden_copy_leaves_the_recipient_s_email_as_it_was(
    db: Session, notified_email_events: list[str], event_type: str, to: object
) -> None:
    email_log = _delivered_email(db)

    _receive(db, event_type, email_log, to)

    assert (email_log.status, email_log.clicked_at, email_log.bounced_at, email_log.failed_at) == (
        "delivered",
        None,
        None,
        None,
    )
    assert (email_log.opened_at, email_log.machine_opened_at, email_log.open_count) == (None, None, 0)
    assert notified_email_events == []


@pytest.mark.parametrize(
    "to",
    [[_RECIPIENT], ["Contact@Jardins-Guillot.test"], [f"Jardins Guillot <{_RECIPIENT}>"], _RECIPIENT, None, [None]],
)
def test_an_event_of_the_recipient_or_of_nobody_named_is_applied(
    db: Session, notified_email_events: list[str], to: object
) -> None:
    email_log = _delivered_email(db)

    _receive(db, "email.clicked", email_log, to)

    assert email_log.status == "clicked"
    assert email_log.clicked_at is not None
    assert notified_email_events == ["email_clicked"]


@pytest.mark.parametrize(
    ("recipient_email", "to"),
    [
        ("info@jardins-hélène.test", ["info@xn--jardins-hlne-6dbm.test"]),
        ("info@jardins-hélène.test", ["info@jardins-hélène.test"]),
        ("hélène@jardins-guillot.test", ["helene@jardins-guillot.test"]),
    ],
)
def test_an_event_of_an_accented_address_is_applied_whether_it_names_it_with_or_without_its_accents(
    db: Session, notified_email_events: list[str], recipient_email: str, to: object
) -> None:
    email_log = _delivered_email(db, recipient_email)

    _receive(db, "email.clicked", email_log, to)

    assert email_log.status == "clicked"
