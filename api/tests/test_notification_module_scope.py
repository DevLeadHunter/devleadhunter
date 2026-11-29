"""Each notification is filed under its product module, and a module's list and unread count tell only of that module."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import ExitStack
from datetime import datetime, timedelta
from typing import Any, ClassVar
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Column, Integer, MetaData, String, Table, Text, create_engine, insert, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

import services.notification_service as notification_module
from api.v1.routes.notifications import router as notifications_router
from core.clock import naive_utc_now
from core.database import get_db
from core.product_modules.contract import WEBSITES_MODULE_KEY, ModuleEmailRefusal, ProductModule
from core.product_modules.module_at_work import ModuleAtWork
from core.product_modules.notification_detail import NotificationActionError, StoredNotification
from core.product_modules.registry import product_module_registry
from enums.sms_message_kind import SmsMessageKind
from migrations import add_notification_module_key
from models.email_log import EmailLog
from models.notification import Notification
from models.sms_message import SmsMessage
from models.user import User
from services.auth_service import get_current_user
from services.notification_detail_service import NotificationDetailService
from services.notification_service import NotificationService
from services.scheduled_email_service import scheduled_email_service
from services.sms_service import sms_service


class _SiteCareModule(ProductModule):
    """A module whose notifications carry its key as category and its tag at the head of the body."""

    key: ClassVar[str] = "site-care"
    label: ClassVar[str] = "Entretien de sites"
    notification_tag: ClassVar[str] = "🛠️ Entretien de sites"


class _ReceptionistModule(ProductModule):
    """A module whose notifications use a category of their own, and its tag at the head of the body."""

    key: ClassVar[str] = "ai-assistant"
    label: ClassVar[str] = "Assistant IA"
    notification_tag: ClassVar[str] = "🤖 Assistant IA"


class _LabModule(ProductModule):
    """A module whose tag holds a LIKE wildcard."""

    key: ClassVar[str] = "lab"
    label: ClassVar[str] = "Labo"
    notification_tag: ClassVar[str] = "🧪 Lab_1"


class _MailingModule(ProductModule):
    """A module that notes which module was at work when the core handed it an email to send, or refuses it."""

    key: ClassVar[str] = "mailing"
    label: ClassVar[str] = "Module d’envoi"
    enabled_by_default: ClassVar[bool] = True

    def __init__(self) -> None:
        self.modules_at_work: list[str | None] = []
        self.refusal: str | None = None

    async def send_scheduled_email(self, db: Session, *, user_id: int, record_key: str, subject: str, body: str) -> str:
        if self.refusal is not None:
            raise ModuleEmailRefusal(self.refusal)
        self.modules_at_work.append(ModuleAtWork.key())
        return "Mail envoyé"

    async def send_notification_email(
        self, db: Session, notification: StoredNotification, case_key: str, *, subject: str, body: str
    ) -> str:
        if self.refusal is not None:
            raise NotificationActionError(self.refusal)
        self.modules_at_work.append(ModuleAtWork.key())
        return "Mail envoyé"


def _skip_activity_log(**_entry: object) -> None:
    """Stands for the activity feed, which writes through its own session."""


@pytest.fixture
def installed_modules() -> Iterator[None]:
    """The three modules, installed on the core's registry."""
    product_module_registry.use([_SiteCareModule(), _ReceptionistModule(), _LabModule()])
    yield
    product_module_registry.use([])


@pytest.fixture
def mailing_module() -> Iterator[_MailingModule]:
    """The module that sends emails, installed and switched on."""
    module = _MailingModule()
    product_module_registry.use([module])
    yield module
    product_module_registry.use([])


@pytest.fixture
def owner(db: Session) -> User:
    """The owner of the notifications."""
    user = User(name="Camille Martin", email="owner@example.com", hashed_password="x", role="USER")
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def client(db: Session, owner: User) -> TestClient:
    """The notifications router, as the owner."""
    application = FastAPI()
    application.include_router(notifications_router)
    application.dependency_overrides[get_db] = lambda: db
    application.dependency_overrides[get_current_user] = lambda: owner
    return TestClient(application)


@pytest.fixture
def dispatched(monkeypatch: pytest.MonkeyPatch) -> Iterator[AsyncMock]:
    """The notifications raised by a new service or by the shared one, none of them stored, logged or pushed."""
    dispatch = AsyncMock()
    monkeypatch.setattr(NotificationService, "_dispatch", dispatch)
    monkeypatch.setattr(
        NotificationService, "_resolve_prospect_name", staticmethod(lambda _db, _id, fallback: fallback)
    )
    with ExitStack() as patches:
        patches.enter_context(patch.object(notification_module.notification_service, "_dispatch", dispatch))
        patches.enter_context(patch.object(notification_module.activity_log_service, "record", _skip_activity_log))
        yield dispatch


def _stored(db: Session, owner: User, module_key: str, *, title: str, is_read: bool = False) -> Notification:
    """A notification already stored under a module."""
    row = Notification(
        user_id=owner.id,
        category="email",
        module_key=module_key,
        level="info",
        title=title,
        body="Corps",
        url="/dashboard",
        read_at=datetime(2026, 11, 29, 9, 0) if is_read else None,
    )
    db.add(row)
    db.commit()
    return row


def _titles(page: dict[str, Any]) -> list[str]:
    """The titles of a history page, newest first."""
    return [item["title"] for item in page["items"]]


class TestTheHistoryOfAModule:
    @pytest.fixture(autouse=True)
    def notifications(self, db: Session, owner: User) -> None:
        """Two notifications of the websites module (one read), two of site care, one of the receptionist."""
        _stored(db, owner, WEBSITES_MODULE_KEY, title="Démo ouverte", is_read=True)
        _stored(db, owner, "site-care", title="Site piraté")
        _stored(db, owner, WEBSITES_MODULE_KEY, title="Vente")
        _stored(db, owner, "ai-assistant", title="Abonnement")
        _stored(db, owner, "site-care", title="Page ouverte", is_read=True)

    def test_a_module_lists_only_its_notifications_and_counts_only_its_unread_ones(self, client: TestClient) -> None:
        page: dict[str, Any] = client.get("/notifications/history", params={"module_key": "site-care"}).json()

        assert (_titles(page), page["unread_count"]) == (["Page ouverte", "Site piraté"], 1)
        assert {item["module_key"] for item in page["items"]} == {"site-care"}

    def test_the_websites_module_lists_the_core_s_own(self, client: TestClient) -> None:
        page: dict[str, Any] = client.get("/notifications/history", params={"module_key": "websites"}).json()

        assert (_titles(page), page["unread_count"]) == (["Vente", "Démo ouverte"], 1)

    def test_without_a_module_every_notification_is_listed(self, client: TestClient) -> None:
        page: dict[str, Any] = client.get("/notifications/history").json()

        assert (len(page["items"]), page["unread_count"]) == (5, 3)

    def test_marking_a_module_s_notifications_read_leaves_the_others_unread(
        self, client: TestClient, db: Session
    ) -> None:
        response = client.post("/notifications/read-all", params={"module_key": "site-care"})

        unread_titles: list[str] = list(
            db.execute(select(Notification.title).where(Notification.read_at.is_(None)).order_by(Notification.id))
            .scalars()
            .all()
        )
        assert (response.status_code, unread_titles) == (204, ["Vente", "Abonnement"])

    def test_marking_every_notification_read_still_works_without_a_module(
        self, client: TestClient, db: Session
    ) -> None:
        client.post("/notifications/read-all")

        assert db.query(Notification).filter(Notification.read_at.is_(None)).count() == 0


@pytest.mark.usefixtures("installed_modules")
class TestTheModuleOfANewNotification:
    def _raise_module_event(self, *, category: str, body: str, module_key: str | None = None) -> None:
        asyncio.run(
            NotificationService().notify_module_event(
                user_id=1,
                category=category,
                level="info",
                title="Titre",
                body=body,
                url="/dashboard",
                module_key=module_key,
            )
        )

    def test_a_named_module_wins(self, dispatched: AsyncMock) -> None:
        with ModuleAtWork.during("ai-assistant"):
            self._raise_module_event(category="site-care", body="Texte", module_key="lab")

        assert dispatched.await_args.kwargs["module_key"] == "lab"

    def test_the_module_at_work_files_its_event(self, dispatched: AsyncMock) -> None:
        with ModuleAtWork.during("ai-assistant"):
            self._raise_module_event(category="assistant", body="S’est abonné")

        assert dispatched.await_args.kwargs["module_key"] == "ai-assistant"

    def test_a_module_s_key_as_category_files_it(self, dispatched: AsyncMock) -> None:
        self._raise_module_event(category="site-care", body="🛠️ Entretien de sites · site piraté.")

        assert dispatched.await_args.kwargs["module_key"] == "site-care"

    def test_a_module_s_tag_heading_the_body_files_it(self, dispatched: AsyncMock) -> None:
        self._raise_module_event(category="assistant", body="🤖 Assistant IA · S’est abonné")

        assert dispatched.await_args.kwargs["module_key"] == "ai-assistant"

    def test_an_event_no_module_claims_goes_to_the_websites_module(self, dispatched: AsyncMock) -> None:
        self._raise_module_event(category="assistant", body="S’est abonné")

        assert dispatched.await_args.kwargs["module_key"] == WEBSITES_MODULE_KEY

    def test_a_page_visit_and_an_sms_are_filed_under_their_module(self, dispatched: AsyncMock) -> None:
        service = NotificationService()
        asyncio.run(
            service.notify_module_page_event(
                None,
                module_key="site-care",
                page_events={"site_care_page_opened": ("👀", "info", "A ouvert la page préparée pour lui")},
                activity_category="site_care",
                user_id=1,
                prospect_id=None,
                event_name="site_care_page_opened",
                fallback_name="Garage Fabre",
            )
        )
        asyncio.run(service.notify_sms_event(None, user_id=1, event_name="sms_delivered", module_key="ai-assistant"))
        asyncio.run(service.notify_sms_event(None, user_id=1, event_name="sms_delivered"))

        assert [call.kwargs["module_key"] for call in dispatched.await_args_list] == ["site-care", "ai-assistant", None]


@pytest.mark.usefixtures("installed_modules")
class TestTheModuleOfAnEmail:
    def _email_log(self, db: Session, owner: User, module_key: str) -> EmailLog:
        email_log = EmailLog(
            user_id=owner.id,
            recipient_email="contact@garage-fabre.test",
            subject="Votre site",
            body_html="<p>Bonjour</p>",
            provider="resend",
            module_key=module_key,
        )
        db.add(email_log)
        db.commit()
        return email_log

    def _raise_reply(self, db: Session, owner: User, email_log_id: int | None, module_key: str | None = None) -> None:
        asyncio.run(
            NotificationService().notify_email_event(
                db,
                user_id=owner.id,
                event_name="email_replied",
                recipient_email="contact@garage-fabre.test",
                subject="Votre site",
                email_log_id=email_log_id,
                module_key=module_key,
            )
        )

    def test_a_reply_to_a_module_s_email_is_filed_and_tagged_under_it(
        self, db: Session, owner: User, dispatched: AsyncMock
    ) -> None:
        email_log = self._email_log(db, owner, "site-care")

        self._raise_reply(db, owner, email_log.id)

        assert (dispatched.await_args.kwargs["module_key"], dispatched.await_args.kwargs["body"]) == (
            "site-care",
            "🛠️ Entretien de sites · T'a répondu ! : « Votre site »",
        )

    def test_a_reply_to_a_websites_email_stays_with_the_core(
        self, db: Session, owner: User, dispatched: AsyncMock
    ) -> None:
        email_log = self._email_log(db, owner, WEBSITES_MODULE_KEY)

        self._raise_reply(db, owner, email_log.id)

        assert (dispatched.await_args.kwargs["module_key"], dispatched.await_args.kwargs["body"]) == (
            WEBSITES_MODULE_KEY,
            "T'a répondu ! : « Votre site »",
        )

    def test_an_email_with_no_log_takes_the_module_it_is_given(
        self, db: Session, owner: User, dispatched: AsyncMock
    ) -> None:
        self._raise_reply(db, owner, None, module_key="site-care")
        self._raise_reply(db, owner, None)

        assert [call.kwargs["module_key"] for call in dispatched.await_args_list] == ["site-care", WEBSITES_MODULE_KEY]

    def test_an_unsubscribe_takes_the_module_of_the_last_email_sent_to_that_address(
        self, db: Session, owner: User, dispatched: AsyncMock
    ) -> None:
        self._email_log(db, owner, WEBSITES_MODULE_KEY)
        self._email_log(db, owner, "site-care")

        asyncio.run(
            NotificationService().notify_email_event(
                db, user_id=owner.id, event_name="email_unsubscribed", recipient_email="Contact@Garage-Fabre.test"
            )
        )

        assert dispatched.await_args.kwargs["module_key"] == "site-care"


def test_a_dispatched_notification_is_stored_under_its_module(
    engine: Engine, db: Session, owner: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(notification_module, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setattr(notification_module.push_service, "notify", AsyncMock())

    with patch.object(notification_module.activity_log_service, "record", _skip_activity_log):
        asyncio.run(
            NotificationService().notify_sms_event(
                db,
                user_id=owner.id,
                event_name="sms_delivered",
                fallback_name="+33600000000",
                module_key="ai-assistant",
            )
        )
        asyncio.run(NotificationService().notify_sms_event(db, user_id=owner.id, event_name="sms_delivered"))

    assert list(db.execute(select(Notification.module_key).order_by(Notification.id)).scalars()) == [
        "ai-assistant",
        WEBSITES_MODULE_KEY,
    ]


def test_an_sms_is_told_under_the_module_it_is_filed_under() -> None:
    written_from_a_module = SmsMessage(module_key="site-care", body="Bonjour", kind=SmsMessageKind.PROSPECTING.value)
    written_from_the_websites = SmsMessage(
        module_key=WEBSITES_MODULE_KEY, body="Bonjour", kind=SmsMessageKind.PROSPECTING.value
    )

    assert (sms_service.module_key_of(written_from_a_module), sms_service.module_key_of(written_from_the_websites)) == (
        "site-care",
        None,
    )


@pytest.mark.usefixtures("dispatched")
class TestTheEmailsTheCoreHandsToAModule:
    @pytest.fixture
    def notification(self, db: Session, owner: User) -> Notification:
        """A notification of the mailing module, whose case « site-7 » offers an email."""
        row = Notification(
            user_id=owner.id, category="mailing", module_key="mailing", level="info", title="Garage", body="", url="/"
        )
        db.add(row)
        db.commit()
        return row

    def _plan_module_email(self, db: Session, owner: User) -> int:
        """An email of the mailing module for its record 7, planned in nine hours; its id."""
        return scheduled_email_service.schedule_module_email(
            db,
            user_id=owner.id,
            module_key="mailing",
            record_key="7",
            recipient_email="contact@garage-fabre.test",
            subject="Objet",
            body_text="Bonjour,\n\nTexte.",
            scheduled_at=naive_utc_now() + timedelta(hours=9),
        ).id

    def _plan_notification_email(self, db: Session, owner: User, notification: Notification) -> int:
        """The email of the notification's case, planned in nine hours; its id."""
        return scheduled_email_service.schedule_notification_email(
            db,
            user_id=owner.id,
            notification_id=notification.id,
            case_key="site-7",
            recipient_email="contact@garage-fabre.test",
            subject="Objet",
            body_text="Bonjour,\n\nTexte.",
            scheduled_at=naive_utc_now() + timedelta(hours=9),
        ).id

    def test_the_module_sends_them_as_the_module_at_work(
        self, db: Session, owner: User, notification: Notification, mailing_module: _MailingModule
    ) -> None:
        planned_id: int = self._plan_module_email(db, owner)

        asyncio.run(scheduled_email_service.send_now(db, owner.id, planned_id))
        asyncio.run(
            NotificationDetailService().send_email(db, notification, "site-7", subject="Objet", body="Bonjour.")
        )

        assert mailing_module.modules_at_work == ["mailing", "mailing"]

    def test_a_planned_email_that_fails_is_told_under_its_module(
        self,
        db: Session,
        owner: User,
        notification: Notification,
        mailing_module: _MailingModule,
        dispatched: AsyncMock,
    ) -> None:
        mailing_module.refusal = "Ce prospect a demandé à ne plus être contacté."
        module_email_id: int = self._plan_module_email(db, owner)
        notification_email_id: int = self._plan_notification_email(db, owner, notification)

        asyncio.run(scheduled_email_service.send_now(db, owner.id, module_email_id))
        asyncio.run(scheduled_email_service.send_now(db, owner.id, notification_email_id))

        assert [call.kwargs["module_key"] for call in dispatched.await_args_list] == ["mailing", "mailing"]


@pytest.mark.usefixtures("installed_modules")
def test_the_migration_files_the_stored_notifications_of_each_module_once() -> None:
    engine: Engine = create_engine("sqlite://")
    old_notifications = Table(
        "notifications",
        MetaData(),
        Column("id", Integer, primary_key=True),
        Column("category", String(32)),
        Column("body", Text),
    )
    old_notifications.create(engine)
    with engine.begin() as conn:
        conn.execute(
            insert(old_notifications),
            [
                {"category": "site-care", "body": "🛠️ Entretien de sites · site piraté."},
                {"category": "assistant", "body": "🤖 Assistant IA · S’est abonné"},
                {"category": "sms", "body": "🛠️ Entretien de sites · SMS livré"},
                {"category": "email", "body": "T'a répondu ! : « Votre site »"},
                {"category": "demo", "body": "🧪 LabX1 · ressemble au tag sans l’être"},
            ],
        )

    add_notification_module_key.run_migration(engine)
    add_notification_module_key.run_migration(engine)

    with engine.connect() as conn:
        module_keys: list[str] = list(conn.execute(select(Notification.module_key).order_by(Notification.id)).scalars())
    assert module_keys == ["site-care", "ai-assistant", "site-care", WEBSITES_MODULE_KEY, WEBSITES_MODULE_KEY]
