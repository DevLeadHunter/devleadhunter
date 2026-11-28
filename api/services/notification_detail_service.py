"""
The detail page of a notification: what its module tells of it, the photographs of its sites, and on each case the
email it offers — written by Claude, sent by the module — or the owner's « no email ».

A notification raised before its module said what it was about is read again by the module from its link and its
date: the old notifications get the same page as the new ones.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, ClassVar

from sqlalchemy.orm import Session

from core.clock import naive_utc_now
from core.database import SessionLocal
from core.product_modules.contract import ProductModule
from core.product_modules.notification_detail import (
    NotificationActionError,
    NotificationCase,
    NotificationDetail,
    NotificationEmailRequest,
    NotificationProblemView,
    StoredNotification,
)
from core.product_modules.registry import product_module_registry
from models.email_signature import EmailSignature
from models.notification import Notification
from schemas.notification import (
    NotificationCaseOut,
    NotificationDetailResponse,
    NotificationEmailDraftResponse,
    NotificationEmailOut,
    NotificationEvidenceOut,
    NotificationFactOut,
    NotificationLinkOut,
    NotificationOut,
    NotificationScreenshotOut,
    NotificationScreenshotsOut,
    NotificationTagOut,
)
from services.email_signatures import get_default_signature
from services.prospect_email_writer import ProspectEmailWriting, prospect_email_writer
from services.r2_storage_service import r2_storage
from services.site_screenshot_service import SiteScreenshot, SiteScreenshotError, site_screenshot_service

logger = logging.getLogger(__name__)

_DASHBOARD_PATH: str = "/dashboard"
_DECLINED: str = "declined"
_SENT: str = "sent"
_VIEW_LABELS: dict[str, str] = {"problem": "Le problème", "desktop": "Sur ordinateur", "mobile": "Sur téléphone"}


@dataclass(frozen=True)
class _CaseScreenshots:
    """The photographs of a case as stored on the notification (``attachments``)."""

    status: str
    website_url: str
    started_at: datetime | None
    items: list[dict[str, Any]]
    failure: str | None
    version: int

    @classmethod
    def read(cls, stored: object) -> _CaseScreenshots | None:
        """The stored entry of a case, None when there is none or it cannot be read."""
        if not isinstance(stored, dict):
            return None
        entry: dict[str, Any] = {str(key): value for key, value in stored.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
        started_at: datetime | None = None
        if isinstance(entry.get("started_at"), str):
            try:
                started_at = datetime.fromisoformat(entry["started_at"])
            except ValueError:
                started_at = None
        items: object = entry.get("items")
        return cls(
            status=str(entry.get("status") or ""),
            website_url=str(entry.get("website_url") or ""),
            started_at=started_at,
            items=[item for item in items if isinstance(item, dict)] if isinstance(items, list) else [],  # pyright: ignore[reportUnknownVariableType]
            failure=entry.get("failure") if isinstance(entry.get("failure"), str) else None,
            version=entry["version"] if isinstance(entry.get("version"), int) else 1,
        )


class NotificationDetailService:
    """Builds a notification's page and carries out the owner's answers on its cases."""

    PENDING_STALE_AFTER: ClassVar[timedelta] = timedelta(minutes=6)
    FAILURE_RETRIED_AFTER: ClassVar[timedelta] = timedelta(hours=1)
    CONCURRENT_CAPTURES: ClassVar[int] = 2
    CAPTURE_VERSION: ClassVar[int] = 2

    def __init__(self) -> None:
        self._capture_tasks: set[asyncio.Task[None]] = set()
        self._attachments_lock: asyncio.Lock | None = None
        self._capture_slots: asyncio.Semaphore | None = None

    @staticmethod
    def stored(row: Notification) -> StoredNotification:
        """
        A stored notification as its module reads it.

        Args:
            row: The notification row.

        Returns:
            Its fields, the payload empty when it has none.
        """
        return StoredNotification(
            id=row.id,
            user_id=row.user_id,
            category=row.category,
            title=row.title,
            body=row.body,
            url=row.url,
            payload=dict(row.payload or {}),
            created_at=row.created_at,
        )

    @staticmethod
    def notification_out(row: Notification) -> NotificationOut:
        """
        A notification as the history and its page show it.

        Args:
            row: The notification row.

        Returns:
            Its public fields.
        """
        return NotificationOut(
            id=row.id,
            category=row.category,
            level=row.level,
            title=row.title,
            body=row.body,
            url=row.url,
            read=row.read_at is not None,
            created_at=row.created_at,
        )

    @staticmethod
    def module_of(row: Notification) -> ProductModule | None:
        """The installed product module a notification was raised under, None for one of the core's."""
        return product_module_registry.get(row.category)

    def describe(self, db: Session, row: Notification) -> NotificationDetail | None:
        """
        What the notification's module tells of it; stores what the module worked out for an old notification.

        Args:
            db: Active database session.
            row: The notification row.

        Returns:
            The module's description, None for a core notification or when the module has nothing to add (or fails).
        """
        module: ProductModule | None = self.module_of(row)
        if module is None:
            return None
        try:
            detail: NotificationDetail | None = module.notification_detail(db, self.stored(row))
        except Exception:
            logger.warning(
                "[NotificationDetail] %s could not describe notification %s", module.key, row.id, exc_info=True
            )
            db.rollback()
            return None
        if detail is not None and detail.payload and not row.payload:
            row.payload = dict(detail.payload)
            db.commit()
        return detail

    async def detail(self, db: Session, row: Notification) -> NotificationDetailResponse:
        """
        Everything a notification's page shows; starts the photographs a case still lacks.

        Args:
            db: Active database session.
            row: The notification row, the current user's.

        Returns:
            The notification, its module's cases with their photographs and their email, and where « Ouvrir » leads.
        """
        detail: NotificationDetail | None = self.describe(db, row)
        module: ProductModule | None = self.module_of(row)
        cases: list[NotificationCaseOut] = []
        decisions: dict[str, Any] = dict(row.decisions or {})
        for case in detail.cases if detail is not None else []:
            screenshots: NotificationScreenshotsOut = await self._screenshots_of(row, case)
            cases.append(self._case_out(case, screenshots, decisions.get(case.key)))
        open_url: str = self._dashboard_path(detail.open_url if detail is not None else None) or row.url
        return NotificationDetailResponse(
            notification=self.notification_out(row),
            module_label=module.label if module is not None else None,
            open_url=open_url if self._is_dashboard_path(open_url) and open_url != _DASHBOARD_PATH else None,
            open_label=detail.open_label if detail is not None else None,
            cases=cases,
        )

    async def draft_email(
        self, db: Session, row: Notification, case_key: str, *, should_rewrite: bool = False
    ) -> NotificationEmailDraftResponse:
        """
        The email a case asks for, to be read again before it leaves: the one already written, else a new one.

        Args:
            db: Active database session; its connection goes back to the pool while Claude writes.
            row: The notification row.
            case_key: The case.
            should_rewrite: True to have Claude write it again, the kept one replaced.

        Returns:
            The recipient, the subject, the text and the signature the email will carry.

        Raises:
            NotificationActionError: No email can leave for the case; the reason is in French.
        """
        module: ProductModule = self._module_or_refuse(row)
        request: NotificationEmailRequest = module.notification_email_request(db, self.stored(row), case_key)
        signature_name: str | None = self._signature_name(db, row.user_id)
        kept_draft: dict[str, Any] | None = self._kept_draft(row, case_key)
        if kept_draft is not None and not should_rewrite:
            return NotificationEmailDraftResponse(
                recipient_email=request.recipient_email,
                recipient_name=request.recipient_name,
                subject=str(kept_draft.get("subject") or ""),
                body=str(kept_draft.get("body") or ""),
                is_written_by_model=kept_draft.get("is_written_by_model") is True,
                signature_name=signature_name,
            )
        db.commit()
        writing: ProspectEmailWriting = await prospect_email_writer.write(request.brief)
        self._keep_draft(
            db,
            row,
            case_key,
            {
                "subject": writing.email.subject,
                "body": writing.email.body,
                "is_written_by_model": writing.is_written_by_model,
                "written_at": naive_utc_now().isoformat(),
            },
        )
        return NotificationEmailDraftResponse(
            recipient_email=request.recipient_email,
            recipient_name=request.recipient_name,
            subject=writing.email.subject,
            body=writing.email.body,
            is_written_by_model=writing.is_written_by_model,
            signature_name=signature_name,
        )

    def save_email_draft(self, db: Session, row: Notification, case_key: str, *, subject: str, body: str) -> None:
        """
        Keep the owner's changes to the email of a case, so reopening it shows them.

        Args:
            db: Active database session.
            row: The notification row.
            case_key: The case.
            subject: The subject as the owner left it.
            body: The text as the owner left it.

        Raises:
            NotificationActionError: The email of the case was never written.
        """
        kept_draft: dict[str, Any] | None = self._kept_draft(row, case_key)
        if kept_draft is None:
            raise NotificationActionError("Ce mail n’a pas encore été écrit.")
        self._keep_draft(db, row, case_key, {**kept_draft, "subject": subject.strip(), "body": body.strip()})

    async def send_email(self, db: Session, row: Notification, case_key: str, *, subject: str, body: str) -> str:
        """
        Send the email of a case as the owner kept it, through its module.

        Args:
            db: Active database session.
            row: The notification row.
            case_key: The case.
            subject: The subject kept.
            body: The text kept, paragraphs separated by a blank line.

        Returns:
            What left, in French.

        Raises:
            NotificationActionError: The email cannot leave; the reason is in French.
        """
        clean_subject: str = subject.strip()
        clean_body: str = body.strip()
        if not clean_subject or not clean_body:
            raise NotificationActionError("L’objet et le message ne peuvent pas être vides.")
        module: ProductModule = self._module_or_refuse(row)
        sent_label: str = await module.send_notification_email(
            db, self.stored(row), case_key, subject=clean_subject, body=clean_body
        )
        db.refresh(row)
        self._record_decision(
            db, row, case_key, {"decision": _SENT, "at": naive_utc_now().isoformat(), "label": sent_label}
        )
        self._forget_draft(db, row, case_key)
        return sent_label

    def decline(self, db: Session, row: Notification, case_key: str) -> None:
        """
        Keep the owner's « no email » on a case.

        Args:
            db: Active database session.
            row: The notification row.
            case_key: The case.

        Raises:
            NotificationActionError: The notification has no such case, or its email already left.
        """
        case: NotificationCase = self._case_or_refuse(db, row, case_key)
        if case.email is not None and case.email.sent_label:
            raise NotificationActionError("Le mail est déjà parti.")
        self._record_decision(db, row, case_key, {"decision": _DECLINED, "at": naive_utc_now().isoformat()})

    def prepare_in_background(self, notification_id: int) -> None:
        """
        Start the photographs of a notification just raised, so its page is complete when the owner opens it.

        Args:
            notification_id: The notification.
        """
        try:
            task: asyncio.Task[None] = asyncio.get_running_loop().create_task(self._prepare(notification_id))
        except RuntimeError:
            return
        self._capture_tasks.add(task)
        task.add_done_callback(self._capture_tasks.discard)

    @staticmethod
    def screenshot_keys(attachments: dict[str, Any] | None) -> list[str]:
        """
        Every bucket key of a notification's photographs, to purge them with it.

        Args:
            attachments: The notification's ``attachments``.

        Returns:
            The keys.
        """
        keys: list[str] = []
        for stored in (attachments or {}).values():
            entry: _CaseScreenshots | None = _CaseScreenshots.read(stored)
            for item in entry.items if entry is not None else []:
                keys.extend(str(item[name]) for name in ("key", "full_key") if isinstance(item.get(name), str))
        return keys

    async def _prepare(self, notification_id: int) -> None:
        """Describe a new notification and photograph the sites of its cases."""
        try:
            with SessionLocal() as db:
                row: Notification | None = db.get(Notification, notification_id)
                if row is None:
                    return
                detail: NotificationDetail | None = self.describe(db, row)
                module_key: str = row.category
                cases_with_a_site: list[NotificationCase] = [
                    case for case in (detail.cases if detail else []) if case.website_url
                ]
            for case in cases_with_a_site:
                await self._start_capture(notification_id, module_key, case)
        except Exception:
            logger.warning("[NotificationDetail] could not prepare notification %s", notification_id, exc_info=True)

    async def _screenshots_of(self, row: Notification, case: NotificationCase) -> NotificationScreenshotsOut:
        """The photographs of a case's site; starts them when missing, stale, failed long ago, or without the problem."""
        if not case.website_url:
            return NotificationScreenshotsOut(status="none")
        entry: _CaseScreenshots | None = _CaseScreenshots.read((row.attachments or {}).get(case.key))
        now: datetime = naive_utc_now()
        is_missing_the_problem_photograph: bool = (
            entry is not None and case.problem_view is not None and entry.version < self.CAPTURE_VERSION
        )
        if entry is not None and entry.website_url == case.website_url and not is_missing_the_problem_photograph:
            age: timedelta | None = now - entry.started_at if entry.started_at is not None else None
            if entry.status == "ready":
                return NotificationScreenshotsOut(status="ready", items=self._screenshot_items(entry))
            if entry.status == "failed" and (age is None or age < self.FAILURE_RETRIED_AFTER):
                return NotificationScreenshotsOut(status="failed", failure=entry.failure)
            if entry.status == "pending" and age is not None and age < self.PENDING_STALE_AFTER:
                return NotificationScreenshotsOut(status="pending")
        await self._start_capture(row.id, row.category, case)
        return NotificationScreenshotsOut(status="pending")

    @staticmethod
    def _screenshot_items(entry: _CaseScreenshots) -> list[NotificationScreenshotOut]:
        """The stored photographs of a case, as the page shows them."""
        items: list[NotificationScreenshotOut] = []
        for item in entry.items:
            view: object = item.get("view")
            url: object = item.get("url")
            if view not in _VIEW_LABELS or not isinstance(url, str):
                continue
            label: object = item.get("label")
            full_url: object = item.get("full_url")
            items.append(
                NotificationScreenshotOut(
                    view="problem" if view == "problem" else "desktop" if view == "desktop" else "mobile",
                    label=label if isinstance(label, str) and label else _VIEW_LABELS[str(view)],
                    url=url,
                    full_url=full_url if isinstance(full_url, str) else None,
                )
            )
        return items

    async def _start_capture(self, notification_id: int, module_key: str, case: NotificationCase) -> None:
        """Mark a case's photographs as being taken and take them in the background."""
        website_url: str = case.website_url or ""
        await self._write_case_screenshots(
            notification_id,
            case.key,
            {
                "status": "pending",
                "version": self.CAPTURE_VERSION,
                "website_url": website_url,
                "started_at": naive_utc_now().isoformat(),
                "items": [],
            },
        )
        task: asyncio.Task[None] = asyncio.get_running_loop().create_task(
            self._capture(notification_id, module_key, case.key, website_url, case.problem_view)
        )
        self._capture_tasks.add(task)
        task.add_done_callback(self._capture_tasks.discard)

    async def _capture(
        self,
        notification_id: int,
        module_key: str,
        case_key: str,
        website_url: str,
        problem_view: NotificationProblemView | None,
    ) -> None:
        """Take a case's photographs, the problem first when its module shows it, or keep why none could be taken."""
        started_at: str = naive_utc_now().isoformat()
        async with self._slots():
            site_outcome, problem_screenshot = await asyncio.gather(
                site_screenshot_service.capture(website_url, key_prefix=(notification_id, case_key)),
                self._capture_problem(notification_id, module_key, case_key, website_url, problem_view),
                return_exceptions=True,
            )
        items: list[dict[str, Any]] = []
        if isinstance(problem_screenshot, SiteScreenshot) and problem_view is not None:
            items.append(self._stored_item(problem_screenshot, problem_view.label))
        if isinstance(site_outcome, list):
            items.extend(self._stored_item(screenshot, None) for screenshot in site_outcome)
        entry: dict[str, Any] = {
            "status": "ready" if items else "failed",
            "version": self.CAPTURE_VERSION,
            "website_url": website_url,
            "started_at": started_at,
            "items": items,
        }
        if not items:
            is_explained_failure: bool = isinstance(site_outcome, SiteScreenshotError)
            entry["failure"] = str(site_outcome) if is_explained_failure else "La page n’a pas pu être photographiée."
            if not is_explained_failure:
                logger.warning("[NotificationDetail] screenshots of %s failed: %r", website_url, site_outcome)
        replaced_keys: list[str] = await self._write_case_screenshots(notification_id, case_key, entry)
        if replaced_keys:
            try:
                await asyncio.to_thread(r2_storage.delete_many, replaced_keys)
            except Exception:
                logger.warning("[NotificationDetail] old screenshots of notification %s kept", notification_id)

    async def _capture_problem(
        self,
        notification_id: int,
        module_key: str,
        case_key: str,
        website_url: str,
        problem_view: NotificationProblemView | None,
    ) -> SiteScreenshot | None:
        """The photograph of a case's problem, on the page its module builds; None when there is none to take."""
        module: ProductModule | None = product_module_registry.get(module_key)
        if problem_view is None or module is None:
            return None
        try:
            page_html: str | None = await module.notification_problem_page(website_url, problem_view)
            if not page_html:
                return None
            return await site_screenshot_service.capture_page(page_html, key_prefix=(notification_id, case_key))
        except Exception:
            logger.warning(
                "[NotificationDetail] the problem of %s could not be photographed", website_url, exc_info=True
            )
            return None

    @staticmethod
    def _stored_item(screenshot: SiteScreenshot, label: str | None) -> dict[str, Any]:
        """A photograph as the notification's ``attachments`` keep it."""
        return {
            "view": screenshot.view,
            "label": label,
            "url": screenshot.url,
            "full_url": screenshot.full_url,
            "key": screenshot.key,
            "full_key": screenshot.full_key,
        }

    async def _write_case_screenshots(self, notification_id: int, case_key: str, entry: dict[str, Any]) -> list[str]:
        """
        Store a case's photographs on its notification, one writer at a time.

        Returns:
            The bucket keys of the photographs this entry replaces.
        """
        async with self._lock():
            return await asyncio.to_thread(self._store_case_screenshots, notification_id, case_key, entry)

    def _store_case_screenshots(self, notification_id: int, case_key: str, entry: dict[str, Any]) -> list[str]:
        """Merge a case's entry into the notification's ``attachments`` (own session)."""
        with SessionLocal() as db:
            row: Notification | None = db.get(Notification, notification_id)
            if row is None:
                return []
            attachments: dict[str, Any] = dict(row.attachments or {})
            replaced_keys: list[str] = (
                self.screenshot_keys({case_key: attachments[case_key]}) if case_key in attachments else []
            )
            attachments[case_key] = entry
            row.attachments = attachments
            db.commit()
            kept_keys: set[str] = set(self.screenshot_keys({case_key: entry}))
            return [key for key in replaced_keys if key not in kept_keys]

    def _case_out(
        self, case: NotificationCase, screenshots: NotificationScreenshotsOut, decision: object
    ) -> NotificationCaseOut:
        """A case as the page shows it."""
        return NotificationCaseOut(
            key=case.key,
            title=case.title,
            subtitle=case.subtitle,
            tag=NotificationTagOut(label=case.tag.label, tone=case.tag.tone) if case.tag is not None else None,
            summary=case.summary,
            facts=[NotificationFactOut(label=fact.label, value=fact.value) for fact in case.facts],
            links=[NotificationLinkOut(label=link.label, url=link.url) for link in case.links if link.url],
            evidence=[NotificationEvidenceOut(title=item.title, items=list(item.items)) for item in case.evidence],
            website_url=case.website_url,
            open_url=self._dashboard_path(case.open_url),
            screenshots=screenshots,
            email=self._email_out(case, decision),
        )

    @staticmethod
    def _email_out(case: NotificationCase, decision: object) -> NotificationEmailOut | None:
        """Where a case's email stands: what the module says, then the owner's answer kept on the notification."""
        if case.email is None:
            return None
        recipient: str | None = case.email.recipient_email
        if case.email.sent_label:
            return NotificationEmailOut(status="sent", recipient_email=recipient, sent_label=case.email.sent_label)
        stored: dict[str, Any] = (
            {str(key): value for key, value in decision.items()} if isinstance(decision, dict) else {}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
        )
        if stored.get("decision") == _SENT and isinstance(stored.get("label"), str):
            return NotificationEmailOut(status="sent", recipient_email=recipient, sent_label=str(stored["label"]))
        if stored.get("decision") == _DECLINED:
            return NotificationEmailOut(status="declined", recipient_email=recipient)
        if case.email.refusal:
            return NotificationEmailOut(status="unavailable", recipient_email=recipient, refusal=case.email.refusal)
        return NotificationEmailOut(status="available", recipient_email=recipient)

    def _case_or_refuse(self, db: Session, row: Notification, case_key: str) -> NotificationCase:
        """The case of a notification, or the reason there is none."""
        detail: NotificationDetail | None = self.describe(db, row)
        case: NotificationCase | None = next(
            (each for each in (detail.cases if detail is not None else []) if each.key == case_key), None
        )
        if case is None:
            raise NotificationActionError("Ce cas n’existe plus dans la notification.")
        return case

    def _module_or_refuse(self, row: Notification) -> ProductModule:
        """The notification's module, or the reason no action is possible."""
        module: ProductModule | None = self.module_of(row)
        if module is None:
            raise NotificationActionError("Cette notification ne propose pas d’écrire.")
        return module

    @staticmethod
    def _signature_name(db: Session, user_id: int) -> str | None:
        """The name of the signature every email of the owner carries, None when the owner has no default one."""
        signature: EmailSignature | None = get_default_signature(db, user_id)
        return signature.name if signature is not None and signature.content_html else None

    @staticmethod
    def _kept_draft(row: Notification, case_key: str) -> dict[str, Any] | None:
        """The email already written for a case, None when it was not."""
        kept: object = (row.email_drafts or {}).get(case_key)
        if not isinstance(kept, dict):
            return None
        return {str(key): value for key, value in kept.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]

    @staticmethod
    def _keep_draft(db: Session, row: Notification, case_key: str, draft: dict[str, Any]) -> None:
        """Keep the email of a case on the notification."""
        drafts: dict[str, Any] = dict(row.email_drafts or {})
        drafts[case_key] = draft
        row.email_drafts = drafts
        db.commit()

    @staticmethod
    def _forget_draft(db: Session, row: Notification, case_key: str) -> None:
        """Drop the email of a case once it left."""
        drafts: dict[str, Any] = dict(row.email_drafts or {})
        if drafts.pop(case_key, None) is not None:
            row.email_drafts = drafts or None
            db.commit()

    @staticmethod
    def _record_decision(db: Session, row: Notification, case_key: str, decision: dict[str, Any]) -> None:
        """Keep the owner's answer on a case."""
        decisions: dict[str, Any] = dict(row.decisions or {})
        decisions[case_key] = decision
        row.decisions = decisions
        db.commit()

    @staticmethod
    def _is_dashboard_path(url: str | None) -> bool:
        """Whether a link stays inside the dashboard (never an outside address)."""
        return url is not None and (
            url == _DASHBOARD_PATH or url.startswith((f"{_DASHBOARD_PATH}/", f"{_DASHBOARD_PATH}?"))
        )

    def _dashboard_path(self, url: str | None) -> str | None:
        """A link kept only when it stays inside the dashboard."""
        return url if self._is_dashboard_path(url) else None

    def _lock(self) -> asyncio.Lock:
        """The lock of the ``attachments`` writes, made on the running loop."""
        if self._attachments_lock is None:
            self._attachments_lock = asyncio.Lock()
        return self._attachments_lock

    def _slots(self) -> asyncio.Semaphore:
        """The captures allowed at the same time, made on the running loop."""
        if self._capture_slots is None:
            self._capture_slots = asyncio.Semaphore(self.CONCURRENT_CAPTURES)
        return self._capture_slots


notification_detail_service = NotificationDetailService()
