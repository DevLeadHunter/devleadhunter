"""An email written from a module's pages and planned for later: it leaves through its module, which may refuse it."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import ClassVar

import pytest
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from core.clock import naive_utc_now
from core.product_modules.contract import ModuleEmailRefusal, ProductModule
from core.product_modules.registry import product_module_registry
from migrations import add_scheduled_email_module_key
from models.scheduled_email import ScheduledEmail
from models.user import User
from services.scheduled_email_service import KIND_MODULE_EMAIL, scheduled_email_service


class _SendingModule(ProductModule):
    """A module that keeps the planned emails it is asked to send, or refuses them."""

    key: ClassVar[str] = "sending-module"
    label: ClassVar[str] = "Module d’envoi"
    enabled_by_default: ClassVar[bool] = True

    def __init__(self) -> None:
        self.sent: list[tuple[int, str, str, str]] = []
        self.refusal: str | None = None

    async def send_scheduled_email(self, db: Session, *, user_id: int, record_key: str, subject: str, body: str) -> str:
        if self.refusal is not None:
            raise ModuleEmailRefusal(self.refusal)
        self.sent.append((user_id, record_key, subject, body))
        return "Mail envoyé à contact@entreprise.test"


@pytest.fixture
def sending_module() -> Iterator[_SendingModule]:
    """The module, installed and switched on."""
    module = _SendingModule()
    product_module_registry.use([module])
    yield module
    product_module_registry.use([])


@pytest.fixture
def owner(db: Session) -> User:
    """The owner of the planned emails."""
    user = User(name="Léo", email="leo@example.com", hashed_password="x", role="USER")
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def worker_sessions(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    """The scheduled emails' worker opens its sessions on the test's database."""
    monkeypatch.setattr("services.scheduled_email_service.SessionLocal", sessionmaker(bind=engine))


def _plan(db: Session, owner: User) -> ScheduledEmail:
    """An email of the module for its record 42, planned in nine hours."""
    return scheduled_email_service.schedule_module_email(
        db,
        user_id=owner.id,
        module_key="sending-module",
        record_key="42",
        recipient_email="contact@entreprise.test",
        subject="Objet",
        body_text="Bonjour,\n\nTexte.",
        scheduled_at=naive_utc_now() + timedelta(hours=9),
    )


def _send_due_emails(db: Session, planned: ScheduledEmail) -> None:
    """Let the planned email's time come, then run the worker once."""
    planned.scheduled_at = naive_utc_now() - timedelta(minutes=1)
    db.commit()
    asyncio.run(scheduled_email_service.dispatch_due())
    db.refresh(planned)


@pytest.mark.usefixtures("worker_sessions")
class TestTheModuleEmailPlannedForLater:
    def test_it_leaves_through_its_module_when_its_time_comes(
        self, db: Session, owner: User, sending_module: _SendingModule
    ) -> None:
        planned: ScheduledEmail = _plan(db, owner)

        _send_due_emails(db, planned)

        assert (planned.status, planned.kind, planned.module_key) == ("sent", KIND_MODULE_EMAIL, "sending-module")
        assert sending_module.sent == [(owner.id, "42", "Objet", "Bonjour,\n\nTexte.")]

    def test_a_refusal_of_the_module_fails_it_with_the_reason(
        self, db: Session, owner: User, sending_module: _SendingModule
    ) -> None:
        sending_module.refusal = "Déjà écrit le 30 novembre."
        planned: ScheduledEmail = _plan(db, owner)

        _send_due_emails(db, planned)

        assert (planned.status, planned.error_message) == ("failed", "Déjà écrit le 30 novembre.")

    def test_a_module_no_longer_installed_fails_it(self, db: Session, owner: User) -> None:
        planned: ScheduledEmail = _plan(db, owner)

        _send_due_emails(db, planned)

        assert (planned.status, planned.error_message) == ("failed", "Le module de ce mail n’est plus disponible.")

    def test_only_an_email_still_waiting_for_its_time_counts_as_planned(self, db: Session, owner: User) -> None:
        planned: ScheduledEmail = _plan(db, owner)
        waiting: ScheduledEmail | None = scheduled_email_service.pending_module_email(
            db, user_id=owner.id, module_key="sending-module", record_key="42"
        )
        planned.status = "sending"
        db.commit()

        leaving: ScheduledEmail | None = scheduled_email_service.pending_module_email(
            db, user_id=owner.id, module_key="sending-module", record_key="42"
        )

        assert (waiting, leaving) == (planned, None)


@pytest.mark.parametrize(
    ("send_at", "expected"),
    [
        (datetime(2026, 11, 30, 8, 0), "lundi 30 novembre à 9 h"),
        (datetime(2026, 7, 6, 7, 30), "lundi 6 juillet à 9 h 30"),
    ],
    ids=["winter", "summer-with-minutes"],
)
def test_a_send_time_reads_on_the_clock_of_france(send_at: datetime, expected: str) -> None:
    assert scheduled_email_service.send_time_label(send_at) == expected


def test_the_migration_adds_the_module_key_once(engine: Engine) -> None:
    add_scheduled_email_module_key.run_migration(engine)
    add_scheduled_email_module_key.run_migration(engine)

    with engine.connect() as connection:
        columns = [row[1] for row in connection.exec_driver_sql("PRAGMA table_info(scheduled_emails)")]
    assert columns.count("module_key") == 1
