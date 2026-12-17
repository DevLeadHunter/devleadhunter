"""The page of a notification: its module's cases, the screenshots of their sites, and the email offered on each."""

from __future__ import annotations

import asyncio
import io
import json
from collections.abc import Iterator
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any, ClassVar

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import Column, Integer, MetaData, String, Table, inspect
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

import services.case_screenshots_service as case_screenshots_module
import services.notification_detail_service as detail_module
import services.notification_service as notification_module
from api.v1.routes.notifications import router as notifications_router
from core.clock import naive_utc_now
from core.config import settings
from core.database import get_db
from core.product_modules.contract import ProductModule
from core.product_modules.notification_detail import (
    NotificationActionError,
    NotificationCase,
    NotificationDetail,
    NotificationEmailAction,
    NotificationEmailRequest,
    NotificationProblemPhotograph,
    NotificationProblemView,
    ProspectEmailBrief,
    ProspectEmailSender,
    StoredNotification,
    WrittenProspectEmail,
)
from core.product_modules.registry import product_module_registry
from migrations import (
    add_notification_detail_columns,
    add_notification_email_drafts_column,
    add_scheduled_email_notification_columns,
)
from models.email_signature import EmailSignature
from models.module_case_screenshots import ModuleCaseScreenshots
from models.notification import Notification
from models.scheduled_email import ScheduledEmail
from models.user import User
from schemas.notification import (
    NotificationEmailDraftProgress,
    NotificationEmailDraftRecipient,
    NotificationEmailDraftResponse,
)
from services.auth_service import get_current_user
from services.case_screenshots_service import CaseScreenshotsService
from services.notification_detail_service import NotificationDetailService, NotificationEmailDraftEvent
from services.prospect_email_writer import (
    PartialEmailAnswer,
    ProspectEmailProgress,
    ProspectEmailProgressListener,
    ProspectEmailWriter,
    ProspectEmailWriting,
)
from services.r2_storage_service import r2_storage
from services.scheduled_email_service import KIND_CONVERSATION_REPLY, KIND_NOTIFICATION_EMAIL, scheduled_email_service
from services.site_screenshot_service import (
    ScreenshotFolder,
    SiteScreenshot,
    SiteScreenshotError,
    SiteScreenshotService,
)

_CASE_KEY: str = "site-7"
_WEBSITE: str = "https://www.entreprise.test/"
_PAGE_LINK: str = "https://demo.example/bilan/entreprise-test"


def _brief(**changes: Any) -> ProspectEmailBrief:
    """A brief like a module hands over."""
    values: dict[str, Any] = {
        "purpose": "Prévenir l’entreprise d’un problème vu sur son site.",
        "recipient_name": "Entreprise Test",
        "sender": ProspectEmailSender(name="Camille Martin", presentation="développeuse web à Rennes"),
        "facts": ["Ce qui a été vu : le cadenas manque."],
        "instructions": ["Dis que tu peux t’en occuper."],
        "offer": "La correction coûte 90 €, une seule fois.",
        "link_url": _PAGE_LINK,
        "fallback": WrittenProspectEmail(
            subject="Le cadenas de votre site", paragraphs=["Bonjour,", "Texte.", "Bonne journée,"]
        ),
    }
    values.update(changes)
    return ProspectEmailBrief(**values)


def _case(**changes: Any) -> NotificationCase:
    """A case of the fake module."""
    values: dict[str, Any] = {
        "key": _CASE_KEY,
        "title": "Entreprise Test",
        "summary": "Le site s’ouvre sans cadenas.",
        "website_url": _WEBSITE,
        "open_url": "/dashboard/fake/sites/7",
        "email": NotificationEmailAction(recipient_email="contact@entreprise.test"),
    }
    values.update(changes)
    return NotificationCase(**values)


class _FakeModule(ProductModule):
    """A product module whose notifications are about one site."""

    key: ClassVar[str] = "fake-module"
    label: ClassVar[str] = "Module factice"

    def __init__(self) -> None:
        self.case: NotificationCase = _case()
        self.payload_worked_out: dict[str, Any] | None = None
        self.open_url: str | None = "/dashboard/fake"
        self.seen: list[StoredNotification] = []
        self.sent: list[tuple[str, str, str]] = []
        self.send_refusal: str | None = None
        self.problem_pages_built: list[tuple[str, NotificationProblemView]] = []

    def notification_detail(self, db: Session, notification: StoredNotification) -> NotificationDetail | None:
        self.seen.append(notification)
        return NotificationDetail(
            cases=[self.case], open_url=self.open_url, open_label="Voir le module", payload=self.payload_worked_out
        )

    def notification_email_request(
        self, db: Session, notification: StoredNotification, case_key: str
    ) -> NotificationEmailRequest:
        if case_key != self.case.key:
            raise NotificationActionError("Ce cas n’existe plus.")
        return NotificationEmailRequest(
            recipient_email="contact@entreprise.test", recipient_name="Entreprise Test", brief=_brief()
        )

    async def notification_problem_page(self, website_url: str, problem_view: NotificationProblemView) -> str | None:
        self.problem_pages_built.append((website_url, problem_view))
        return "<html><body><section>Liens cachés</section></body></html>"

    async def send_notification_email(
        self, db: Session, notification: StoredNotification, case_key: str, *, subject: str, body: str
    ) -> str:
        if self.send_refusal is not None:
            raise NotificationActionError(self.send_refusal)
        self.sent.append((case_key, subject, body))
        return "Mail envoyé à contact@entreprise.test"


@pytest.fixture
def fake_module() -> Iterator[_FakeModule]:
    """The fake module, installed on the core's registry."""
    module: _FakeModule = _FakeModule()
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
def background_sessions(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    """The services' own sessions (screenshots written in the background) open on the test's database."""
    monkeypatch.setattr(detail_module, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setattr(case_screenshots_module, "SessionLocal", sessionmaker(bind=engine))


@pytest.fixture
def case_photographs(background_sessions: None, monkeypatch: pytest.MonkeyPatch) -> CaseScreenshotsService:
    """A fresh keeper of the cases' photographs: its slots belong to the test's event loop."""
    fresh_service: CaseScreenshotsService = CaseScreenshotsService()
    monkeypatch.setattr(detail_module, "case_screenshots_service", fresh_service)
    return fresh_service


@pytest.fixture
def service(case_photographs: CaseScreenshotsService) -> NotificationDetailService:
    """A fresh service, on a fresh keeper of the cases' photographs."""
    return NotificationDetailService()


@pytest.fixture
def screenshots_taken(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Screenshots that always succeed, without Google or the bucket; returns the sites photographed."""
    photographed: list[str] = []

    async def capture(
        _self: SiteScreenshotService, website_url: str, *, folder: ScreenshotFolder, framed_page_html: str | None = None
    ) -> list[SiteScreenshot]:
        photographed.append(website_url)
        notification_id, case_key = folder.path.rsplit("/", 1)[-1], folder.case_key
        return [
            SiteScreenshot(
                view="desktop",
                url=f"https://bucket.example/{notification_id}/{case_key}-desktop.webp",
                full_url=f"https://bucket.example/{notification_id}/{case_key}-desktop-full.webp",
                key=f"images/notifications/{notification_id}/{case_key}-desktop.webp",
                full_key=f"images/notifications/{notification_id}/{case_key}-desktop-full.webp",
            ),
            SiteScreenshot(
                view="mobile",
                url=f"https://bucket.example/{notification_id}/{case_key}-mobile.webp",
                full_url=None,
                key=f"images/notifications/{notification_id}/{case_key}-mobile.webp",
                full_key=None,
            ),
        ]

    monkeypatch.setattr(SiteScreenshotService, "capture", capture)
    return photographed


@pytest.fixture
def problem_pages_photographed(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Photographs of a problem's page that always succeed; returns the pages photographed."""
    photographed: list[str] = []

    async def capture_page(_self: SiteScreenshotService, page_html: str, *, folder: ScreenshotFolder) -> SiteScreenshot:
        photographed.append(page_html)
        notification_id, case_key = folder.path.rsplit("/", 1)[-1], folder.case_key
        return SiteScreenshot(
            view="problem",
            url=f"https://bucket.example/{notification_id}/{case_key}-problem.webp",
            full_url=None,
            key=f"images/notifications/{notification_id}/{case_key}-problem.webp",
            full_key=None,
        )

    monkeypatch.setattr(SiteScreenshotService, "capture_page", capture_page)
    return photographed


@pytest.fixture
def emails_written(monkeypatch: pytest.MonkeyPatch) -> list[ProspectEmailBrief]:
    """A writer that numbers the emails it writes; returns the briefs it was handed."""
    briefs: list[ProspectEmailBrief] = []

    async def write(
        _self: ProspectEmailWriter,
        brief: ProspectEmailBrief,
        on_progress: ProspectEmailProgressListener | None = None,
    ) -> ProspectEmailWriting:
        briefs.append(brief)
        if on_progress is not None:
            await on_progress(ProspectEmailProgress(subject=f"Objet {len(briefs)}", body="Bonjour,"))
        email = WrittenProspectEmail(
            subject=f"Objet {len(briefs)}", paragraphs=["Bonjour,", f"Texte {len(briefs)}.", "Bonne journée,"]
        )
        return ProspectEmailWriting(email=email, is_written_by_model=True)

    monkeypatch.setattr(ProspectEmailWriter, "write", write)
    return briefs


def _notification(db: Session, owner: User, *, category: str = "fake-module", **changes: Any) -> Notification:
    """A stored notification."""
    values: dict[str, Any] = {
        "user_id": owner.id,
        "category": category,
        "level": "warning",
        "title": "Entreprise Test",
        "body": "🧪 Factice · site sans cadenas.",
        "url": "/dashboard/fake/sites/7",
    }
    values.update(changes)
    row = Notification(**values)
    db.add(row)
    db.commit()
    return row


def _detail(service: NotificationDetailService, db: Session, row: Notification) -> dict[str, Any]:
    """The page of a notification, after every screenshot started meanwhile is taken."""

    async def run() -> dict[str, Any]:
        response = await service.detail(db, row)
        await asyncio.gather(*list(detail_module.case_screenshots_service._background_tasks))  # pyright: ignore[reportPrivateUsage]
        return response.model_dump()

    return asyncio.run(run())


class TestTheNotificationPage:
    def test_a_core_notification_has_no_case_and_opens_its_own_link(
        self, db: Session, owner: User, service: NotificationDetailService
    ) -> None:
        row = _notification(db, owner, category="email", url="/dashboard/my-prospects?open=3")

        page: dict[str, Any] = _detail(service, db, row)

        assert (page["cases"], page["open_url"], page["module_label"], page["open_label"]) == (
            [],
            "/dashboard/my-prospects?open=3",
            None,
            None,
        )

    def test_a_module_notification_shows_its_cases_and_photographs_their_site(
        self,
        db: Session,
        owner: User,
        service: NotificationDetailService,
        fake_module: _FakeModule,
        screenshots_taken: list[str],
    ) -> None:
        row = _notification(db, owner)

        first: dict[str, Any] = _detail(service, db, row)
        db.refresh(row)
        second: dict[str, Any] = _detail(service, db, row)
        shown: dict[str, Any] = second["cases"][0]["screenshots"]

        assert first["module_label"] == "Module factice"
        assert first["cases"][0]["screenshots"]["status"] == "pending"
        assert (shown["status"], shown["failure"], shown["taken_at"] is not None) == ("ready", None, True)
        assert shown["items"] == [
            {
                "view": "desktop",
                "label": "Sur ordinateur",
                "url": f"https://bucket.example/{owner.id}/{_CASE_KEY}-desktop.webp",
                "full_url": f"https://bucket.example/{owner.id}/{_CASE_KEY}-desktop-full.webp",
            },
            {
                "view": "mobile",
                "label": "Sur téléphone",
                "url": f"https://bucket.example/{owner.id}/{_CASE_KEY}-mobile.webp",
                "full_url": None,
            },
        ]
        assert screenshots_taken == [_WEBSITE]

    def test_two_notifications_of_a_case_show_the_same_photographs_taken_once(
        self,
        db: Session,
        owner: User,
        service: NotificationDetailService,
        fake_module: _FakeModule,
        screenshots_taken: list[str],
    ) -> None:
        first_row = _notification(db, owner)
        second_row = _notification(db, owner)

        _detail(service, db, first_row)
        of_the_first: dict[str, Any] = _detail(service, db, first_row)["cases"][0]["screenshots"]
        of_the_second: dict[str, Any] = _detail(service, db, second_row)["cases"][0]["screenshots"]

        assert of_the_first["status"] == "ready"
        assert of_the_second == of_the_first
        assert screenshots_taken == [_WEBSITE]
        assert db.query(ModuleCaseScreenshots).count() == 1

    def test_a_notification_raised_before_a_case_had_its_own_photographs_shows_those_taken_for_it(
        self,
        db: Session,
        owner: User,
        service: NotificationDetailService,
        fake_module: _FakeModule,
        screenshots_taken: list[str],
    ) -> None:
        earlier_entry: dict[str, Any] = {
            "status": "ready",
            "version": 2,
            "website_url": _WEBSITE,
            "started_at": naive_utc_now().isoformat(),
            "items": [{"view": "desktop", "url": "https://bucket.example/earlier.webp", "key": "images/earlier.webp"}],
        }
        row = _notification(db, owner, attachments={_CASE_KEY: earlier_entry})

        shown: dict[str, Any] = _detail(service, db, row)["cases"][0]["screenshots"]

        assert (shown["status"], [item["url"] for item in shown["items"]]) == (
            "ready",
            ["https://bucket.example/earlier.webp"],
        )
        assert screenshots_taken == []

    def test_a_case_s_problem_is_photographed_first_on_the_page_its_module_builds(
        self,
        db: Session,
        owner: User,
        service: NotificationDetailService,
        fake_module: _FakeModule,
        screenshots_taken: list[str],
        problem_pages_photographed: list[str],
    ) -> None:
        problem_view = NotificationProblemView(label="Ce qui est caché", data={"point_key": "hacked"})
        fake_module.case = _case(problem_view=problem_view)
        row = _notification(db, owner)

        _detail(service, db, row)
        db.refresh(row)
        items: list[dict[str, Any]] = _detail(service, db, row)["cases"][0]["screenshots"]["items"]

        assert [(item["view"], item["label"]) for item in items] == [
            ("problem", "Ce qui est caché"),
            ("desktop", "Sur ordinateur"),
            ("mobile", "Sur téléphone"),
        ]
        assert fake_module.problem_pages_built == [(_WEBSITE, problem_view)]
        assert problem_pages_photographed == ["<html><body><section>Liens cachés</section></body></html>"]

    def test_photographs_taken_before_the_problem_could_be_shown_give_way_to_the_case_s_own(
        self,
        db: Session,
        owner: User,
        service: NotificationDetailService,
        fake_module: _FakeModule,
        screenshots_taken: list[str],
        problem_pages_photographed: list[str],
    ) -> None:
        fake_module.case = _case(problem_view=NotificationProblemView(label="Ce qui est caché"))
        old_entry: dict[str, Any] = {
            "status": "ready",
            "website_url": _WEBSITE,
            "started_at": naive_utc_now().isoformat(),
            "items": [{"view": "desktop", "url": "https://bucket.example/old.webp", "key": "images/old.webp"}],
        }
        row = _notification(db, owner, attachments={_CASE_KEY: old_entry})

        first: dict[str, Any] = _detail(service, db, row)
        db.refresh(row)
        second: dict[str, Any] = _detail(service, db, row)

        assert first["cases"][0]["screenshots"]["status"] == "pending"
        assert second["cases"][0]["screenshots"]["items"][0]["view"] == "problem"
        assert (screenshots_taken, len(problem_pages_photographed)) == ([_WEBSITE], 1)

    def test_what_the_module_worked_out_for_an_old_notification_is_kept(
        self, db: Session, owner: User, service: NotificationDetailService, fake_module: _FakeModule
    ) -> None:
        fake_module.case = _case(website_url=None)
        fake_module.payload_worked_out = {"site_id": 7}
        row = _notification(db, owner)

        _detail(service, db, row)
        _detail(service, db, row)

        db.refresh(row)
        assert row.payload == {"site_id": 7}
        assert [seen.payload for seen in fake_module.seen] == [{}, {"site_id": 7}]

    def test_a_site_that_cannot_be_photographed_says_why_and_is_tried_again_later(
        self,
        db: Session,
        owner: User,
        service: NotificationDetailService,
        fake_module: _FakeModule,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        attempts: list[str] = []

        async def refuse(
            _self: SiteScreenshotService,
            website_url: str,
            *,
            folder: ScreenshotFolder,
            framed_page_html: str | None = None,
        ) -> list[SiteScreenshot]:
            attempts.append(website_url)
            raise SiteScreenshotError("Le site ne répond pas.")

        monkeypatch.setattr(SiteScreenshotService, "capture", refuse)
        row = _notification(db, owner)
        _detail(service, db, row)
        db.refresh(row)

        failed: dict[str, Any] = _detail(service, db, row)
        kept: ModuleCaseScreenshots = db.query(ModuleCaseScreenshots).one()
        db.refresh(kept)
        kept.entry = {**kept.entry, "started_at": (naive_utc_now() - timedelta(hours=2)).isoformat()}
        db.commit()
        _detail(service, db, row)

        assert failed["cases"][0]["screenshots"] == {
            "status": "failed",
            "items": [],
            "failure": "Le site ne répond pas.",
            "taken_at": None,
        }
        assert attempts == [_WEBSITE, _WEBSITE]

    def test_an_outside_link_never_becomes_the_page_s_button(
        self, db: Session, owner: User, service: NotificationDetailService, fake_module: _FakeModule
    ) -> None:
        fake_module.case = _case(website_url=None, open_url="https://ailleurs.example/piege")
        fake_module.open_url = "//ailleurs.example"
        row = _notification(db, owner)

        page: dict[str, Any] = _detail(service, db, row)

        assert (page["open_url"], page["cases"][0]["open_url"]) == ("/dashboard/fake/sites/7", None)

    @pytest.mark.parametrize(
        ("email", "decision", "expected"),
        [
            (NotificationEmailAction(recipient_email="a@b.test"), None, ("available", None, None)),
            (
                NotificationEmailAction(recipient_email=None, refusal="Pas d’adresse e-mail pour ce prospect."),
                None,
                ("unavailable", "Pas d’adresse e-mail pour ce prospect.", None),
            ),
            (
                NotificationEmailAction(recipient_email="a@b.test", sent_label="Message envoyé le 2 novembre"),
                {"decision": "declined"},
                ("sent", None, "Message envoyé le 2 novembre"),
            ),
            (NotificationEmailAction(recipient_email="a@b.test"), {"decision": "declined"}, ("declined", None, None)),
            (
                NotificationEmailAction(recipient_email="a@b.test"),
                {"decision": "sent", "label": "Mail envoyé à a@b.test"},
                ("sent", None, "Mail envoyé à a@b.test"),
            ),
        ],
    )
    def test_the_email_of_a_case_reads_the_module_then_the_owner_s_answer(
        self,
        db: Session,
        owner: User,
        service: NotificationDetailService,
        fake_module: _FakeModule,
        email: NotificationEmailAction,
        decision: dict[str, Any] | None,
        expected: tuple[str, str | None, str | None],
    ) -> None:
        fake_module.case = _case(website_url=None, email=email)
        row = _notification(db, owner, decisions={_CASE_KEY: decision} if decision else None)

        shown: dict[str, Any] = _detail(service, db, row)["cases"][0]["email"]

        assert (shown["status"], shown["refusal"], shown["sent_label"]) == expected


class TestTheOwnerSAnswers:
    def test_no_email_is_kept_on_the_case(
        self, db: Session, owner: User, service: NotificationDetailService, fake_module: _FakeModule
    ) -> None:
        row = _notification(db, owner)

        service.decline(db, row, _CASE_KEY)

        assert dict(row.decisions or {})[_CASE_KEY]["decision"] == "declined"

    def test_no_email_is_refused_once_the_email_left_or_for_an_unknown_case(
        self, db: Session, owner: User, service: NotificationDetailService, fake_module: _FakeModule
    ) -> None:
        fake_module.case = _case(email=NotificationEmailAction(recipient_email="a@b.test", sent_label="Envoyé"))
        row = _notification(db, owner)

        with pytest.raises(NotificationActionError, match="déjà parti"):
            service.decline(db, row, _CASE_KEY)
        with pytest.raises(NotificationActionError, match="n’existe plus"):
            service.decline(db, row, "site-404")

    def test_the_email_is_sent_by_the_module_as_the_owner_kept_it(
        self, db: Session, owner: User, service: NotificationDetailService, fake_module: _FakeModule
    ) -> None:
        row = _notification(db, owner, decisions={_CASE_KEY: {"decision": "declined"}})

        label: str = asyncio.run(
            service.send_email(db, row, _CASE_KEY, subject="  Objet  ", body="Bonjour,\n\nTexte.\n")
        )

        assert label == "Mail envoyé à contact@entreprise.test"
        assert fake_module.sent == [(_CASE_KEY, "Objet", "Bonjour,\n\nTexte.")]
        assert dict(row.decisions or {})[_CASE_KEY]["decision"] == "sent"

    def test_the_email_written_once_is_shown_again_with_the_owner_s_changes_until_another_is_asked(
        self,
        db: Session,
        owner: User,
        service: NotificationDetailService,
        fake_module: _FakeModule,
        emails_written: list[ProspectEmailBrief],
    ) -> None:
        row = _notification(db, owner)

        written = asyncio.run(service.draft_email(db, row, _CASE_KEY))
        reopened = asyncio.run(service.draft_email(db, row, _CASE_KEY))
        service.save_email_draft(db, row, _CASE_KEY, subject=" Objet retouché ", body="Bonjour,\n\nRetouché.")
        reopened_after_changes = asyncio.run(service.draft_email(db, row, _CASE_KEY))
        rewritten = asyncio.run(service.draft_email(db, row, _CASE_KEY, should_rewrite=True))

        assert (written.subject, reopened.subject, reopened.body) == ("Objet 1", "Objet 1", written.body)
        assert (reopened_after_changes.subject, reopened_after_changes.body) == (
            "Objet retouché",
            "Bonjour,\n\nRetouché.",
        )
        assert (rewritten.subject, len(emails_written)) == ("Objet 2", 2)

    def test_the_kept_email_is_dropped_once_it_left(
        self,
        db: Session,
        owner: User,
        service: NotificationDetailService,
        fake_module: _FakeModule,
        emails_written: list[ProspectEmailBrief],
    ) -> None:
        row = _notification(db, owner)
        asyncio.run(service.draft_email(db, row, _CASE_KEY))

        asyncio.run(service.send_email(db, row, _CASE_KEY, subject="Objet 1", body="Bonjour,\n\nTexte 1."))

        assert row.email_drafts is None

    def test_changes_to_an_email_never_written_are_refused(
        self, db: Session, owner: User, service: NotificationDetailService, fake_module: _FakeModule
    ) -> None:
        row = _notification(db, owner)

        with pytest.raises(NotificationActionError, match="pas encore été écrit"):
            service.save_email_draft(db, row, _CASE_KEY, subject="Objet", body="Bonjour,")

    def test_the_draft_names_the_signature_the_email_will_carry(
        self,
        db: Session,
        owner: User,
        service: NotificationDetailService,
        fake_module: _FakeModule,
        emails_written: list[ProspectEmailBrief],
    ) -> None:
        row = _notification(db, owner)
        unsigned = asyncio.run(service.draft_email(db, row, _CASE_KEY))
        db.add(
            EmailSignature(
                user_id=owner.id, name="Signature Dibodev", content_html="<p>Camille Martin</p>", is_default=True
            )
        )
        db.commit()

        signed = asyncio.run(service.draft_email(db, row, _CASE_KEY))

        assert (unsigned.signature_name, signed.signature_name) == (None, "Signature Dibodev")

    def test_an_empty_email_never_reaches_the_module(
        self, db: Session, owner: User, service: NotificationDetailService, fake_module: _FakeModule
    ) -> None:
        row = _notification(db, owner)

        with pytest.raises(NotificationActionError, match="vides"):
            asyncio.run(service.send_email(db, row, _CASE_KEY, subject="Objet", body="   "))

        assert fake_module.sent == []

    def test_the_module_s_own_wording_stands_in_when_claude_is_off(
        self,
        db: Session,
        owner: User,
        service: NotificationDetailService,
        fake_module: _FakeModule,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(settings, "anthropic_api_key", None)
        row = _notification(db, owner)

        draft = asyncio.run(service.draft_email(db, row, _CASE_KEY))

        assert (draft.subject, draft.body, draft.is_written_by_model) == (
            "Le cadenas de votre site",
            "Bonjour,\n\nTexte.\n\nBonne journée,",
            False,
        )

    def test_a_core_notification_offers_no_email(
        self, db: Session, owner: User, service: NotificationDetailService
    ) -> None:
        row = _notification(db, owner, category="email")

        with pytest.raises(NotificationActionError, match="ne propose pas"):
            asyncio.run(service.draft_email(db, row, _CASE_KEY))


def _followed(
    service: NotificationDetailService, db: Session, row: Notification, case_key: str
) -> list[NotificationEmailDraftEvent]:
    """Every step of a case's email as a drawer follows it, the quiet spells left out."""

    async def collect() -> list[NotificationEmailDraftEvent]:
        return [event async for event in service.open_email_draft(db, row, case_key) if event is not None]

    return asyncio.run(collect())


class TestTheEmailWhileItIsWritten:
    def test_the_email_is_shown_while_claude_writes_it_then_kept(
        self,
        db: Session,
        owner: User,
        service: NotificationDetailService,
        fake_module: _FakeModule,
        emails_written: list[ProspectEmailBrief],
    ) -> None:
        row = _notification(db, owner)

        steps: list[NotificationEmailDraftEvent] = _followed(service, db, row, _CASE_KEY)

        db.refresh(row)
        assert [type(step) for step in steps] == [
            NotificationEmailDraftRecipient,
            NotificationEmailDraftProgress,
            NotificationEmailDraftResponse,
        ]
        assert steps[1] == NotificationEmailDraftProgress(subject="Objet 1", body="Bonjour,")
        assert dict(row.email_drafts or {})[_CASE_KEY]["subject"] == "Objet 1"

    def test_a_module_is_told_when_the_email_kept_for_a_case_was_written(
        self,
        db: Session,
        owner: User,
        service: NotificationDetailService,
        fake_module: _FakeModule,
        emails_written: list[ProspectEmailBrief],
    ) -> None:
        row = _notification(db, owner)
        before_any_email: dict[str, datetime] = service.stored(row).emails_written_at

        _followed(service, db, row, _CASE_KEY)

        db.refresh(row)
        written_at: datetime = service.stored(row).emails_written_at[_CASE_KEY]
        assert before_any_email == {}
        assert row.created_at <= written_at <= naive_utc_now()

    def test_a_drawer_opened_meanwhile_follows_the_same_writing_and_closing_it_never_stops_it(
        self,
        db: Session,
        owner: User,
        service: NotificationDetailService,
        fake_module: _FakeModule,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        written_briefs: list[ProspectEmailBrief] = []

        async def slow_write(
            _self: ProspectEmailWriter,
            brief: ProspectEmailBrief,
            on_progress: ProspectEmailProgressListener | None = None,
        ) -> ProspectEmailWriting:
            written_briefs.append(brief)
            await asyncio.sleep(0.05)
            email = WrittenProspectEmail(subject="Objet", paragraphs=["Bonjour,", "Texte.", "Bonne journée,"])
            return ProspectEmailWriting(email=email, is_written_by_model=True)

        monkeypatch.setattr(ProspectEmailWriter, "write", slow_write)
        row = _notification(db, owner)

        async def run() -> NotificationEmailDraftEvent:
            closed_drawer = service.open_email_draft(db, row, _CASE_KEY)
            await anext(closed_drawer)
            await closed_drawer.aclose()
            open_drawer: list[NotificationEmailDraftEvent] = [
                event async for event in service.open_email_draft(db, row, _CASE_KEY) if event is not None
            ]
            return open_drawer[-1]

        last_step: NotificationEmailDraftEvent = asyncio.run(run())

        db.refresh(row)
        assert isinstance(last_step, NotificationEmailDraftResponse) and last_step.subject == "Objet"
        assert len(written_briefs) == 1
        assert dict(row.email_drafts or {})[_CASE_KEY]["subject"] == "Objet"


class TestTheEmailPlannedForLater:
    @pytest.fixture
    def worker_sessions(self, engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
        """The scheduled emails' worker opens its sessions on the test's database."""
        monkeypatch.setattr("services.scheduled_email_service.SessionLocal", sessionmaker(bind=engine))

    @pytest.mark.parametrize(
        ("now", "expected"),
        [
            (datetime(2026, 11, 28, 14, 0), (None, None)),
            (datetime(2026, 11, 28, 20, 0), (datetime(2026, 11, 30, 8, 0), "lundi 30 novembre à 9 h")),
            (datetime(2026, 11, 29, 10, 0), (datetime(2026, 11, 30, 8, 0), "lundi 30 novembre à 9 h")),
            (datetime(2026, 11, 30, 2, 0), (datetime(2026, 11, 30, 8, 0), "lundi 30 novembre à 9 h")),
            (datetime(2026, 12, 4, 19, 30), (datetime(2026, 12, 5, 8, 0), "samedi 5 décembre à 9 h")),
            (datetime(2026, 12, 24, 20, 0), (datetime(2026, 12, 26, 8, 0), "samedi 26 décembre à 9 h")),
        ],
        ids=["saturday-3-pm", "saturday-9-pm", "sunday", "monday-3-am", "friday-8-30-pm", "christmas-eve-9-pm"],
    )
    def test_the_next_morning_is_proposed_only_past_8_pm_on_sundays_and_public_holidays(
        self, service: NotificationDetailService, now: datetime, expected: tuple[datetime | None, str | None]
    ) -> None:
        proposal = service.suggested_send_time(now)

        assert (proposal.suggested_send_at, proposal.suggested_label) == expected

    @pytest.mark.parametrize(
        ("now", "expected"),
        [
            (datetime(2026, 12, 7, 0, 30), (datetime(2026, 12, 7, 8, 0), "aujourd’hui à 9 h")),
            (datetime(2026, 12, 7, 13, 0), (datetime(2026, 12, 8, 8, 0), "demain à 9 h")),
            (datetime(2026, 12, 7, 23, 30), (datetime(2026, 12, 8, 8, 0), "aujourd’hui à 9 h")),
            (datetime(2026, 12, 5, 15, 0), (datetime(2026, 12, 7, 8, 0), "lundi à 9 h")),
            (datetime(2026, 12, 24, 20, 0), (datetime(2026, 12, 26, 8, 0), "samedi à 9 h")),
        ],
        ids=["monday-1-30-am", "monday-2-pm", "tuesday-0-30-am", "saturday-4-pm", "christmas-eve-9-pm"],
    )
    def test_the_next_morning_at_9_is_always_offered_and_said_as_a_button_says_it(
        self, service: NotificationDetailService, now: datetime, expected: tuple[datetime, str]
    ) -> None:
        proposal = service.suggested_send_time(now)

        assert (proposal.morning_send_at, proposal.morning_label) == expected

    def test_an_email_planned_for_the_morning_leaves_then_through_the_module(
        self,
        db: Session,
        owner: User,
        service: NotificationDetailService,
        fake_module: _FakeModule,
        worker_sessions: None,
    ) -> None:
        fake_module.case = _case(website_url=None)
        row = _notification(db, owner)

        label: str = asyncio.run(
            service.send_email(
                db,
                row,
                _CASE_KEY,
                subject="Objet",
                body="Bonjour,\n\nTexte.",
                send_at=naive_utc_now() + timedelta(hours=9),
            )
        )
        planned: dict[str, Any] = _detail(service, db, row)["cases"][0]["email"]
        scheduled: ScheduledEmail = db.query(ScheduledEmail).one()
        scheduled.scheduled_at = naive_utc_now() - timedelta(minutes=1)
        db.commit()
        asyncio.run(scheduled_email_service.dispatch_due())

        db.refresh(row)
        db.refresh(scheduled)
        assert label.startswith("Mail à contact@entreprise.test programmé pour ")
        assert (planned["status"], planned["sent_label"]) == ("scheduled", label)
        assert fake_module.sent == [(_CASE_KEY, "Objet", "Bonjour,\n\nTexte.")]
        assert (scheduled.status, scheduled.kind) == ("sent", KIND_NOTIFICATION_EMAIL)
        assert dict(row.decisions or {})[_CASE_KEY]["decision"] == "sent"

    def test_a_planned_email_the_module_refuses_offers_to_write_again(
        self,
        db: Session,
        owner: User,
        service: NotificationDetailService,
        fake_module: _FakeModule,
        worker_sessions: None,
    ) -> None:
        fake_module.case = _case(website_url=None)
        row = _notification(db, owner)
        asyncio.run(
            service.send_email(
                db, row, _CASE_KEY, subject="Objet", body="Texte.", send_at=naive_utc_now() + timedelta(hours=9)
            )
        )
        scheduled: ScheduledEmail = db.query(ScheduledEmail).one()
        scheduled.scheduled_at = naive_utc_now() - timedelta(minutes=1)
        db.commit()
        fake_module.send_refusal = "Ce prospect a demandé à ne plus être contacté."

        asyncio.run(scheduled_email_service.dispatch_due())

        db.refresh(scheduled)
        db.refresh(row)
        assert (scheduled.status, scheduled.error_message) == (
            "failed",
            "Ce prospect a demandé à ne plus être contacté.",
        )
        assert _detail(service, db, row)["cases"][0]["email"]["status"] == "available"
        assert dict(row.email_drafts or {})[_CASE_KEY]["body"] == "Texte."

    def test_no_email_cancels_the_planned_one(
        self, db: Session, owner: User, service: NotificationDetailService, fake_module: _FakeModule
    ) -> None:
        fake_module.case = _case(website_url=None)
        row = _notification(db, owner)
        asyncio.run(
            service.send_email(
                db, row, _CASE_KEY, subject="Objet", body="Texte.", send_at=naive_utc_now() + timedelta(hours=9)
            )
        )

        service.decline(db, row, _CASE_KEY)

        assert db.query(ScheduledEmail).one().status == "cancelled"
        assert _detail(service, db, row)["cases"][0]["email"]["status"] == "declined"

    def test_cancelling_the_planned_email_offers_it_again_as_it_was_kept(
        self, db: Session, owner: User, service: NotificationDetailService, fake_module: _FakeModule
    ) -> None:
        fake_module.case = _case(website_url=None)
        row = _notification(db, owner)
        asyncio.run(
            service.send_email(
                db, row, _CASE_KEY, subject="Objet", body="Texte.", send_at=naive_utc_now() + timedelta(hours=9)
            )
        )

        service.cancel_scheduled_email(db, row, _CASE_KEY)

        db.refresh(row)
        assert db.query(ScheduledEmail).one().status == "cancelled"
        assert _detail(service, db, row)["cases"][0]["email"]["status"] == "available"
        assert dict(row.email_drafts or {})[_CASE_KEY]["body"] == "Texte."

    def test_an_email_not_planned_or_leaving_is_not_cancelled(
        self, db: Session, owner: User, service: NotificationDetailService, fake_module: _FakeModule
    ) -> None:
        fake_module.case = _case(website_url=None)
        row = _notification(db, owner)
        with pytest.raises(NotificationActionError, match="Aucun mail n’est programmé pour ce cas"):
            service.cancel_scheduled_email(db, row, _CASE_KEY)
        asyncio.run(
            service.send_email(
                db, row, _CASE_KEY, subject="Objet", body="Texte.", send_at=naive_utc_now() + timedelta(hours=9)
            )
        )
        db.query(ScheduledEmail).one().status = "sending"
        db.commit()

        with pytest.raises(NotificationActionError, match="Le mail est en train de partir"):
            service.cancel_scheduled_email(db, row, _CASE_KEY)

        assert _detail(service, db, row)["cases"][0]["email"]["status"] == "scheduled"

    def test_a_conversation_never_shows_a_notification_s_planned_email(self, db: Session, owner: User) -> None:
        for kind in (KIND_CONVERSATION_REPLY, KIND_NOTIFICATION_EMAIL):
            db.add(
                ScheduledEmail(
                    user_id=owner.id,
                    kind=kind,
                    recipient_email="contact@entreprise.test",
                    body_html="<p>Réponse</p>" if kind == KIND_CONVERSATION_REPLY else None,
                    body_text="Texte." if kind == KIND_NOTIFICATION_EMAIL else None,
                    scheduled_at=naive_utc_now() + timedelta(hours=1),
                    status="pending",
                )
            )
        db.commit()

        items: list[dict[str, Any]] = scheduled_email_service.thread_items(
            db, owner.id, None, "contact@entreprise.test"
        )

        assert [item["body_html"] for item in items] == ["<p>Réponse</p>"]


class TestTheRoutes:
    @pytest.fixture
    def client(self, db: Session, owner: User, background_sessions: None) -> TestClient:
        """The notifications router, as the owner."""
        application = FastAPI()
        application.include_router(notifications_router)
        application.dependency_overrides[get_db] = lambda: db
        application.dependency_overrides[get_current_user] = lambda: owner
        return TestClient(application)

    def test_a_refused_email_answers_409_with_the_reason(
        self, client: TestClient, db: Session, owner: User, fake_module: _FakeModule
    ) -> None:
        fake_module.send_refusal = "Ce prospect a demandé à ne plus être contacté."
        row = _notification(db, owner)

        response = client.post(
            f"/notifications/{row.id}/cases/{_CASE_KEY}/email", json={"subject": "Objet", "body": "Bonjour,"}
        )

        assert (response.status_code, response.json()["detail"]) == (
            409,
            "Ce prospect a demandé à ne plus être contacté.",
        )

    def test_the_kept_email_is_read_again_changed_and_rewritten_only_when_asked(
        self, client: TestClient, db: Session, owner: User, fake_module: _FakeModule, emails_written: list[Any]
    ) -> None:
        row = _notification(db, owner)
        draft_path: str = f"/notifications/{row.id}/cases/{_CASE_KEY}/email-draft"

        written = client.post(draft_path).json()
        saved = client.put(draft_path, json={"subject": "Objet retouché", "body": "Bonjour,"})
        reopened = client.post(draft_path).json()
        rewritten = client.post(f"{draft_path}?rewrite=true").json()

        assert (written["subject"], saved.status_code, reopened["subject"]) == ("Objet 1", 204, "Objet retouché")
        assert (rewritten["subject"], len(emails_written)) == ("Objet 2", 2)

    def test_the_email_streams_as_server_sent_events(
        self, client: TestClient, db: Session, owner: User, fake_module: _FakeModule, emails_written: list[Any]
    ) -> None:
        row = _notification(db, owner)

        response = client.post(f"/notifications/{row.id}/cases/{_CASE_KEY}/email-draft/stream")

        event_names: list[str] = [
            line[len("event: ") :] for line in response.text.splitlines() if line.startswith("event: ")
        ]
        assert (response.status_code, response.headers["content-type"].split(";")[0]) == (200, "text/event-stream")
        assert response.headers["x-accel-buffering"] == "no"
        assert event_names == ["recipient", "progress", "draft"]

    def test_a_case_without_email_refuses_the_stream_with_409(
        self, client: TestClient, db: Session, owner: User, fake_module: _FakeModule
    ) -> None:
        row = _notification(db, owner)

        response = client.post(f"/notifications/{row.id}/cases/site-404/email-draft/stream")

        assert (response.status_code, response.json()["detail"]) == (409, "Ce cas n’existe plus.")

    def test_a_planned_email_is_cancelled_once(
        self, client: TestClient, db: Session, owner: User, fake_module: _FakeModule
    ) -> None:
        row = _notification(db, owner)
        scheduled_email_path: str = f"/notifications/{row.id}/cases/{_CASE_KEY}/scheduled-email"
        client.post(
            f"/notifications/{row.id}/cases/{_CASE_KEY}/email",
            json={
                "subject": "Objet",
                "body": "Bonjour,",
                "send_at": (naive_utc_now() + timedelta(hours=9)).isoformat(),
            },
        )

        cancelled = client.delete(scheduled_email_path)
        cancelled_again = client.delete(scheduled_email_path)

        assert cancelled.status_code == 204
        assert (cancelled_again.status_code, cancelled_again.json()["detail"]) == (
            409,
            "Aucun mail n’est programmé pour ce cas.",
        )

    def test_another_owner_s_notification_is_not_found(
        self, client: TestClient, db: Session, owner: User, fake_module: _FakeModule
    ) -> None:
        stranger = User(name="Autre", email="autre@example.com", hashed_password="x", role="USER")
        db.add(stranger)
        db.commit()
        row = _notification(db, stranger)

        assert client.get(f"/notifications/{row.id}/detail").status_code == 404
        assert client.put(f"/notifications/{row.id}/cases/{_CASE_KEY}/decline").status_code == 404


class TestTheWriter:
    @staticmethod
    def _answer(subject: str, paragraphs: list[str], stop_reason: str = "end_turn") -> SimpleNamespace:
        """A message of Claude carrying the JSON asked for."""
        return SimpleNamespace(
            stop_reason=stop_reason,
            content=[SimpleNamespace(type="text", text=json.dumps({"subject": subject, "paragraphs": paragraphs}))],
        )

    def _written(
        self,
        monkeypatch: pytest.MonkeyPatch,
        answer: SimpleNamespace,
        brief: ProspectEmailBrief,
        shown: list[ProspectEmailProgress] | None = None,
    ) -> Any:
        """What the writer hands back for Claude's answer, streamed a few characters at a time."""
        monkeypatch.setattr(settings, "anthropic_api_key", "sk-test")
        writer: ProspectEmailWriter = ProspectEmailWriter()
        answer_text: str = answer.content[0].text

        async def stream_message(_request: dict[str, Any], on_answer_text: Any) -> SimpleNamespace:
            for end in range(7, len(answer_text) + 7, 7):
                await on_answer_text(answer_text[:end])
            return answer

        async def show(progress: ProspectEmailProgress) -> None:
            if shown is not None:
                shown.append(progress)

        monkeypatch.setattr(writer, "_stream_message", stream_message)
        return asyncio.run(writer.write(brief, on_progress=show))

    def test_the_email_is_shown_while_claude_writes_it(self, monkeypatch: pytest.MonkeyPatch) -> None:
        shown: list[ProspectEmailProgress] = []
        answer = self._answer(
            "Le cadenas de votre site",
            ["Bonjour !", f"La correction coûte 90 € — une fois. {_PAGE_LINK}", "Bonne journée,"],
        )

        self._written(monkeypatch, answer, _brief(), shown)

        assert shown[0] == ProspectEmailProgress(subject="L", body="")
        assert shown[-1] == ProspectEmailProgress(
            subject="Le cadenas de votre site",
            body=f"Bonjour.\n\nLa correction coûte 90 €, une fois. {_PAGE_LINK}\n\nBonne journée,",
        )
        assert len(set(shown)) == len(shown)

    def test_claude_s_email_is_kept_its_punctuation_brought_back_to_the_rules(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answer = self._answer(
            "Le cadenas de votre site !",
            [
                "Bonjour !",
                "Je suis Camille Martin — développeuse web à Rennes. Votre site s’ouvre sans cadenas !",
                f"La correction coûte 90 €, une seule fois. Tout est noté ici : {_PAGE_LINK}",
                "Si cela ne vous intéresse pas, dites-le-moi.",
                "Bonne journée,",
            ],
        )

        writing = self._written(monkeypatch, answer, _brief())

        assert writing.is_written_by_model is True
        assert writing.email.subject == "Le cadenas de votre site"
        assert writing.email.paragraphs[:2] == [
            "Bonjour,",
            "Je suis Camille Martin, développeuse web à Rennes. Votre site s’ouvre sans cadenas.",
        ]

    @pytest.mark.parametrize(
        "paragraphs",
        [
            ["Bonjour,", f"Aucun prix ici. {_PAGE_LINK}", "Dites-le-moi si non.", "Bonne journée,"],
            ["Bonjour,", "La correction coûte 90 €, une seule fois.", "Dites-le-moi si non.", "Bonne journée,"],
            ["Madame,", f"La correction coûte 90 €. {_PAGE_LINK}", "Dites-le-moi si non.", "Bonne journée,"],
            ["Bonjour,", f"La correction coûte 90 €. {_PAGE_LINK} " + "mot " * 240, "Bonne journée,"],
        ],
        ids=["without-price", "without-link", "without-greeting", "too-long"],
    )
    def test_an_email_the_checks_reject_gives_way_to_the_module_s_wording(
        self, monkeypatch: pytest.MonkeyPatch, paragraphs: list[str]
    ) -> None:
        writing = self._written(monkeypatch, self._answer("Objet", paragraphs), _brief())

        assert (writing.is_written_by_model, writing.email.subject) == (False, "Le cadenas de votre site")

    def test_a_refusal_gives_way_to_the_module_s_wording(self, monkeypatch: pytest.MonkeyPatch) -> None:
        answer = self._answer("Objet", ["Bonjour,", "Texte", "Bonne journée,"], stop_reason="refusal")

        assert self._written(monkeypatch, answer, _brief()).is_written_by_model is False

    @pytest.mark.parametrize(
        ("answer_text", "expected"),
        [
            ('{"subj', ("", [])),
            ('{"subject": "Le cad', ("Le cad", [])),
            ('{"subject": "Le cadenas", "paragraphs": ["Bonjour,", "Je su', ("Le cadenas", ["Bonjour,", "Je su"])),
            ('{"subject": "Un \\"vrai\\" site", "paragraphs": [', ('Un "vrai" site', [])),
            ('{"subject": "Caf\\u00e9 \\u00e', ("Café ", [])),
            ('{"subject": "Ligne\\', ("Ligne", [])),
        ],
        ids=["no-value-yet", "subject-cut", "paragraph-cut", "escaped-quotes", "cut-unicode-escape", "cut-escape"],
    )
    def test_an_answer_cut_anywhere_reads_as_the_email_written_so_far(
        self, answer_text: str, expected: tuple[str, list[str]]
    ) -> None:
        assert PartialEmailAnswer.read(answer_text) == expected


class TestTheScreenshots:
    def test_a_lighthouse_error_is_said_the_way_the_owner_understands_it(self) -> None:
        response = SimpleNamespace(
            json=lambda: {"error": {"message": "Lighthouse returned error: INSECURE_DOCUMENT_REQUEST. The URL…"}},
            status_code=500,
        )

        assert SiteScreenshotService()._failure_of(response) == (  # pyright: ignore[reportPrivateUsage, reportArgumentType]
            "Le navigateur refuse d’ouvrir la page : son certificat de sécurité n’est pas valable."
        )

    def test_the_top_of_the_page_is_kept_and_the_whole_page_on_a_computer(self) -> None:
        buffer = io.BytesIO()
        Image.new("RGB", (1350, 2400), "white").save(buffer, format="PNG")
        service = SiteScreenshotService()

        desktop_top, desktop_page = service._cut(buffer.getvalue(), service.VIEWS[0])  # pyright: ignore[reportPrivateUsage]
        mobile_top, mobile_page = service._cut(buffer.getvalue(), service.VIEWS[1])  # pyright: ignore[reportPrivateUsage]

        assert Image.open(io.BytesIO(desktop_top)).size == (1350, 860)
        assert desktop_page is not None and Image.open(io.BytesIO(desktop_page)).size == (1350, 2400)
        assert (Image.open(io.BytesIO(mobile_top)).size, mobile_page) == ((1350, 840), None)

    def test_the_photograph_of_a_problem_keeps_only_its_frame_and_a_margin(self) -> None:
        page = Image.new("RGB", (1350, 940), "white")
        ImageDraw.Draw(page).rectangle((24, 24, 463, 299), outline="red", width=4)
        page.putpixel((900, 700), (250, 250, 250))
        buffer = io.BytesIO()
        page.save(buffer, format="PNG")
        service = SiteScreenshotService()

        top, whole = service._cut(buffer.getvalue(), service.PROBLEM_VIEW)  # pyright: ignore[reportPrivateUsage]

        assert (Image.open(io.BytesIO(top)).size, whole) == ((488, 324), None)

    @pytest.mark.parametrize("does_google_answer", [True, False], ids=["photographed", "google-fails"])
    def test_the_page_of_a_problem_leaves_the_bucket_once_photographed(
        self, monkeypatch: pytest.MonkeyPatch, does_google_answer: bool
    ) -> None:
        uploaded: list[tuple[str, bytes, str | None]] = []
        deleted: list[str] = []
        photographed_urls: list[str] = []

        def upload_bytes(key: str, data: bytes, content_type: str | None = None) -> str:
            uploaded.append((key, data, content_type))
            return f"https://r2.test/{key}"

        monkeypatch.setattr(r2_storage, "is_configured", lambda: True)
        monkeypatch.setattr(r2_storage, "upload_bytes", upload_bytes)
        monkeypatch.setattr(r2_storage, "delete", deleted.append)

        async def capture_view(
            _self: SiteScreenshotService, _client: Any, page_url: str, *_args: Any
        ) -> SiteScreenshot:
            photographed_urls.append(page_url)
            if not does_google_answer:
                raise SiteScreenshotError("Le site ne répond pas.")
            return SiteScreenshot(view="problem", url="u", full_url=None, key="k", full_key=None)

        monkeypatch.setattr(SiteScreenshotService, "_capture_view", capture_view)

        async def photograph() -> SiteScreenshot | None:
            try:
                return await SiteScreenshotService().capture_page(
                    "<p>é</p>", folder=ScreenshotFolder(path="images/notifications/12", case_key=_CASE_KEY)
                )
            except SiteScreenshotError:
                return None

        screenshot: SiteScreenshot | None = asyncio.run(photograph())

        page_key: str = uploaded[0][0]
        assert (uploaded[0][1:], photographed_urls, deleted) == (
            ("<p>é</p>".encode(), "text/html; charset=utf-8"),
            [f"https://r2.test/{page_key}"],
            [page_key],
        )
        assert (screenshot is not None) is does_google_answer

    def test_the_screenshots_leave_the_bucket_with_their_notification(
        self, db: Session, owner: User, engine: Engine, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(notification_module, "SessionLocal", sessionmaker(bind=engine))
        deleted: list[str] = []
        monkeypatch.setattr("services.r2_storage_service.r2_storage.is_configured", lambda: True)
        monkeypatch.setattr("services.r2_storage_service.r2_storage.delete_many", deleted.extend)
        _notification(
            db,
            owner,
            created_at=naive_utc_now() - timedelta(days=100),
            attachments={
                _CASE_KEY: {
                    "status": "ready",
                    "items": [{"view": "mobile", "url": "u", "key": "images/notifications/1/a.webp"}],
                }
            },
        )

        notification_module.NotificationService.purge_old()

        assert (deleted, db.query(Notification).count()) == (["images/notifications/1/a.webp"], 0)


def test_the_migration_adds_the_three_columns_once() -> None:
    from sqlalchemy import create_engine

    engine = create_engine("sqlite://")
    Table(
        "notifications",
        MetaData(),
        Column("id", Integer, primary_key=True),
        Column("title", String(255)),
    ).create(engine)

    add_notification_detail_columns.run_migration(engine)
    add_notification_detail_columns.run_migration(engine)

    assert {column["name"] for column in inspect(engine).get_columns("notifications")} >= {
        "payload",
        "attachments",
        "decisions",
    }


def test_the_migration_adds_the_email_drafts_column_once() -> None:
    from sqlalchemy import create_engine

    engine = create_engine("sqlite://")
    Table("notifications", MetaData(), Column("id", Integer, primary_key=True)).create(engine)

    add_notification_email_drafts_column.run_migration(engine)
    add_notification_email_drafts_column.run_migration(engine)

    assert "email_drafts" in {column["name"] for column in inspect(engine).get_columns("notifications")}


def test_the_migration_lets_a_scheduled_email_carry_a_notification_s_email_once() -> None:
    from sqlalchemy import Text, create_engine

    engine = create_engine("sqlite://")
    Table(
        "scheduled_emails",
        MetaData(),
        Column("id", Integer, primary_key=True),
        Column("body_html", Text, nullable=False),
    ).create(engine)

    add_scheduled_email_notification_columns.run_migration(engine)
    add_scheduled_email_notification_columns.run_migration(engine)

    assert {column["name"] for column in inspect(engine).get_columns("scheduled_emails")} >= {
        "notification_id",
        "case_key",
        "subject",
        "body_text",
    }
    assert "ix_scheduled_emails_notification_id" in {
        index["name"] for index in inspect(engine).get_indexes("scheduled_emails")
    }


def test_a_module_finds_the_newest_photograph_of_its_case_s_problem(
    db: Session, owner: User, service: NotificationDetailService
) -> None:
    taken_at: datetime = datetime(2026, 11, 28, 22, 0)
    _notification(
        db,
        owner,
        attachments={
            _CASE_KEY: {
                "status": "ready",
                "started_at": taken_at.isoformat(),
                "items": [
                    {"view": "problem", "url": "https://bucket.example/problem.webp", "full_url": None},
                    {"view": "desktop", "url": "https://bucket.example/desktop.webp"},
                ],
            }
        },
    )

    photograph = service.latest_problem_photograph(db, user_id=owner.id, module_key="fake-module", case_key=_CASE_KEY)
    other_case = service.latest_problem_photograph(db, user_id=owner.id, module_key="fake-module", case_key="site-8")

    assert photograph is not None and (photograph.url, photograph.taken_at) == (
        "https://bucket.example/problem.webp",
        taken_at,
    )
    assert other_case is None


def test_a_module_finds_the_photograph_of_the_problem_its_case_shows_now(
    db: Session, owner: User, service: NotificationDetailService
) -> None:
    for day, label in ((28, "Ce qui est caché dans la page"), (29, "Les articles publiés sur le site")):
        _notification(
            db,
            owner,
            attachments={
                _CASE_KEY: {
                    "status": "ready",
                    "version": CaseScreenshotsService.CAPTURE_VERSION,
                    "started_at": datetime(2026, 11, day, 22, 0).isoformat(),
                    "items": [{"view": "problem", "label": label, "url": f"https://bucket.example/{day}.webp"}],
                }
            },
        )

    def photograph_of(label: str | None) -> NotificationProblemPhotograph | None:
        return service.latest_problem_photograph(
            db,
            user_id=owner.id,
            module_key="fake-module",
            case_key=_CASE_KEY,
            problem_view=NotificationProblemView(label=label) if label is not None else None,
        )

    whatever_it_shows: NotificationProblemPhotograph | None = photograph_of(None)
    of_the_hidden_block: NotificationProblemPhotograph | None = photograph_of("Ce qui est caché dans la page")

    assert whatever_it_shows is not None and whatever_it_shows.url == "https://bucket.example/29.webp"
    assert of_the_hidden_block is not None and of_the_hidden_block.url == "https://bucket.example/28.webp"
    assert photograph_of("Les lignes ajoutées à robots.txt") is None
