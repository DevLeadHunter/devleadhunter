"""
The detail page of a notification: what its module tells of it, the photographs of its sites, and on each case the
email it offers — written by Claude, sent by the module — or the owner's « no email ».

A notification raised before its module said what it was about is read again by the module from its link and its
date: the old notifications get the same page as the new ones. The email is shown while Claude writes it, and may
leave later, at a time the owner accepts (the scheduled emails' worker sends it through the module).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.clock import naive_utc_now
from core.database import SessionLocal
from core.product_modules.contract import ProductModule
from core.product_modules.notification_detail import (
    NotificationActionError,
    NotificationCase,
    NotificationDetail,
    NotificationEmailRequest,
    NotificationProblemPhotograph,
    NotificationProblemView,
    ProspectEmailBrief,
    StoredNotification,
)
from core.product_modules.registry import product_module_registry
from enums.scheduled_email_status import ScheduledEmailStatus
from models.email_signature import EmailSignature
from models.notification import Notification
from models.scheduled_email import ScheduledEmail
from schemas.notification import (
    NotificationCaseOut,
    NotificationDetailResponse,
    NotificationEmailDraftFailure,
    NotificationEmailDraftProgress,
    NotificationEmailDraftRecipient,
    NotificationEmailDraftResponse,
    NotificationEmailOut,
    NotificationEmailSendTimeResponse,
    NotificationEvidenceOut,
    NotificationFactOut,
    NotificationLinkOut,
    NotificationOut,
    NotificationScreenshotOut,
    NotificationScreenshotsOut,
    NotificationTagOut,
)
from services.email_signatures import get_default_signature
from services.french_date_formatter import FrenchDateFormatter
from services.prospect_email_writer import ProspectEmailProgress, ProspectEmailWriting, prospect_email_writer
from services.r2_storage_service import r2_storage
from services.scheduled_email_service import ScheduledEmailError, scheduled_email_service
from services.send_policy_service import SENDER_TIMEZONE, ResolvedPolicy, send_policy_service
from services.site_screenshot_service import SiteScreenshot, SiteScreenshotError, site_screenshot_service

logger = logging.getLogger(__name__)

_DASHBOARD_PATH: str = "/dashboard"
_DECLINED: str = "declined"
_SENT: str = "sent"
_SCHEDULED: str = "scheduled"
_VIEW_LABELS: dict[str, str] = {"problem": "Le problème", "desktop": "Sur ordinateur", "mobile": "Sur téléphone"}
_DRAFT_FAILURE: str = "Le mail n’a pas pu être rédigé."

NotificationEmailDraftEvent = (
    NotificationEmailDraftRecipient
    | NotificationEmailDraftProgress
    | NotificationEmailDraftResponse
    | NotificationEmailDraftFailure
    | None
)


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


class _EmailDraftWriting:
    """The email of one case while Claude writes it, followed by every drawer open on the case."""

    QUIET_SECONDS: ClassVar[float] = 15.0

    def __init__(self) -> None:
        self._progress: NotificationEmailDraftProgress | None = None
        self._outcome: NotificationEmailDraftResponse | NotificationEmailDraftFailure | None = None
        self._version: int = 0
        self._change: asyncio.Condition = asyncio.Condition()

    async def show(self, progress: ProspectEmailProgress) -> None:
        """
        Let the drawers see the email as Claude has written it so far.

        Args:
            progress: The subject and the text written so far.
        """
        async with self._change:
            self._progress = NotificationEmailDraftProgress(subject=progress.subject, body=progress.body)
            self._version += 1
            self._change.notify_all()

    async def finish(self, outcome: NotificationEmailDraftResponse | NotificationEmailDraftFailure) -> None:
        """
        Hand the drawers the email to read again, or why none could be written.

        Args:
            outcome: The checked email, or the failure.
        """
        async with self._change:
            self._outcome = outcome
            self._version += 1
            self._change.notify_all()

    async def follow(self) -> AsyncIterator[NotificationEmailDraftEvent]:
        """
        The email as it grows, then the email to read again or the failure.

        Returns:
            Each new state of the text, None when nothing changed for a while, and last the outcome.
        """
        seen_version: int = 0
        while True:
            has_changed: bool = True
            async with self._change:
                try:
                    await asyncio.wait_for(
                        self._change.wait_for(partial(self._has_changed_since, seen_version)), self.QUIET_SECONDS
                    )
                except TimeoutError:
                    has_changed = False
                seen_version = self._version
                progress: NotificationEmailDraftProgress | None = self._progress
                outcome: NotificationEmailDraftResponse | NotificationEmailDraftFailure | None = self._outcome
            if outcome is not None:
                yield outcome
                return
            yield progress if has_changed else None

    def _has_changed_since(self, version: int) -> bool:
        """Whether the writing moved on since a drawer last saw it."""
        return self._version != version


class NotificationDetailService:
    """Builds a notification's page and carries out the owner's answers on its cases."""

    PENDING_STALE_AFTER: ClassVar[timedelta] = timedelta(minutes=6)
    FAILURE_RETRIED_AFTER: ClassVar[timedelta] = timedelta(hours=1)
    CONCURRENT_CAPTURES: ClassVar[int] = 2
    CAPTURE_VERSION: ClassVar[int] = 2
    GOOD_SENDING_HOURS: ClassVar[ResolvedPolicy] = ResolvedPolicy(
        daily_cap=1,
        days_of_week=[0, 1, 2, 3, 4, 5],
        window_start_hour=9,
        window_end_hour=20,
        spacing_minutes=1,
        follow_up_delay_days=1,
    )
    PHOTOGRAPH_SEARCH_DEPTH: ClassVar[int] = 200

    def __init__(self) -> None:
        self._background_tasks: set[asyncio.Task[None]] = set()
        self._attachments_lock: asyncio.Lock | None = None
        self._capture_slots: asyncio.Semaphore | None = None
        self._draft_writings: dict[tuple[int, str], _EmailDraftWriting] = {}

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
        scheduled_statuses: dict[int, str] = self._scheduled_email_statuses(db, decisions)
        for case in detail.cases if detail is not None else []:
            screenshots: NotificationScreenshotsOut = await self._screenshots_of(row, case)
            cases.append(self._case_out(case, screenshots, decisions.get(case.key), scheduled_statuses))
        open_url: str = self._dashboard_path(detail.open_url if detail is not None else None) or row.url
        return NotificationDetailResponse(
            notification=self.notification_out(row),
            module_label=module.label if module is not None else None,
            open_url=open_url if self._is_dashboard_path(open_url) and open_url != _DASHBOARD_PATH else None,
            open_label=detail.open_label if detail is not None else None,
            cases=cases,
        )

    def open_email_draft(
        self, db: Session, row: Notification, case_key: str, *, should_rewrite: bool = False
    ) -> AsyncIterator[NotificationEmailDraftEvent]:
        """
        Follow the email a case asks for: the one already written, else the one Claude is writing for it.

        Claude writes in the background: a drawer closed before the end leaves the email written and kept, and a
        drawer opened meanwhile follows the same writing instead of starting another.

        Args:
            db: Active database session, released before any wait (its connection goes back to the pool).
            row: The notification row.
            case_key: The case.
            should_rewrite: True to have Claude write it again, the kept one replaced.

        Returns:
            Who the email goes to, then its text as Claude writes it (None when nothing changed for a while), and
            last the email to read again or why none could be written.

        Raises:
            NotificationActionError: No email can leave for the case; the reason is in French.
        """
        module: ProductModule = self._module_or_refuse(row)
        request: NotificationEmailRequest = module.notification_email_request(db, self.stored(row), case_key)
        recipient: NotificationEmailDraftRecipient = NotificationEmailDraftRecipient(
            recipient_email=request.recipient_email,
            recipient_name=request.recipient_name,
            signature_name=self._signature_name(db, row.user_id),
        )
        kept_draft: dict[str, Any] | None = self._kept_draft(row, case_key)
        writing: _EmailDraftWriting | None = self._draft_writings.get((row.id, case_key))
        if writing is None and (kept_draft is None or should_rewrite):
            writing = self._start_draft_writing(row.id, case_key, request.brief, recipient)
        db.commit()
        return self._draft_events(recipient, writing, kept_draft)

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
            NotificationActionError: No email can leave for the case, or none could be written; the reason is in French.
        """
        async for event in self.open_email_draft(db, row, case_key, should_rewrite=should_rewrite):
            if isinstance(event, NotificationEmailDraftResponse):
                return event
            if isinstance(event, NotificationEmailDraftFailure):
                raise NotificationActionError(event.detail)
        raise NotificationActionError(_DRAFT_FAILURE)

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

    async def send_email(
        self,
        db: Session,
        row: Notification,
        case_key: str,
        *,
        subject: str,
        body: str,
        send_at: datetime | None = None,
    ) -> str:
        """
        Send the email of a case as the owner kept it, through its module, now or at the time he accepted.

        Args:
            db: Active database session.
            row: The notification row.
            case_key: The case.
            subject: The subject kept.
            body: The text kept, paragraphs separated by a blank line.
            send_at: When to send it (naive UTC), None to send it now.

        Returns:
            What left, or when it will leave, in French.

        Raises:
            NotificationActionError: The email cannot leave; the reason is in French.
        """
        clean_subject: str = subject.strip()
        clean_body: str = body.strip()
        if not clean_subject or not clean_body:
            raise NotificationActionError("L’objet et le message ne peuvent pas être vides.")
        module: ProductModule = self._module_or_refuse(row)
        if send_at is not None:
            return self._schedule_email(
                db, row, module, case_key, subject=clean_subject, body=clean_body, send_at=send_at
            )
        sent_label: str = await module.send_notification_email(
            db, self.stored(row), case_key, subject=clean_subject, body=clean_body
        )
        db.refresh(row)
        self._record_decision(
            db, row, case_key, {"decision": _SENT, "at": naive_utc_now().isoformat(), "label": sent_label}
        )
        self._forget_draft(db, row, case_key)
        return sent_label

    async def send_scheduled_email(self, db: Session, scheduled: ScheduledEmail) -> dict[str, Any]:
        """
        Send a case's email whose time has come, for the scheduled emails' worker.

        Args:
            db: Active database session.
            scheduled: The planned email, claimed by the worker.

        Returns:
            ``{"success": True}``, or ``{"success": False, "error": …}`` with the reason in French.
        """
        row: Notification | None = (
            db.get(Notification, scheduled.notification_id) if scheduled.notification_id else None
        )
        if row is None or not scheduled.case_key:
            return {"success": False, "error": "La notification de ce mail n’existe plus."}
        try:
            await self.send_email(
                db, row, scheduled.case_key, subject=scheduled.subject or "", body=scheduled.body_text or ""
            )
        except NotificationActionError as error:
            return {"success": False, "error": str(error)}
        return {"success": True}

    def decline(self, db: Session, row: Notification, case_key: str) -> None:
        """
        Keep the owner's « no email » on a case; an email planned for later is cancelled.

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
        self._call_off_planned_email(db, row, case_key)
        self._record_decision(db, row, case_key, {"decision": _DECLINED, "at": naive_utc_now().isoformat()})

    def cancel_scheduled_email(self, db: Session, row: Notification, case_key: str) -> None:
        """
        Call off the email planned for later on a case: the case offers its email again, as the owner left it.

        Args:
            db: Active database session.
            row: The notification row.
            case_key: The case.

        Raises:
            NotificationActionError: No email is planned on the case, or it already left or is leaving.
        """
        if self._scheduled_email_id(dict(row.decisions or {}).get(case_key)) is None:
            raise NotificationActionError("Aucun mail n’est programmé pour ce cas.")
        self._call_off_planned_email(db, row, case_key)
        self._forget_decision(db, row, case_key)

    def suggested_send_time(self, now: datetime | None = None) -> NotificationEmailSendTimeResponse:
        """
        When to send a case's email instead of now: the next morning at 9, past 8 pm, on a Sunday or a public holiday.

        Args:
            now: The current time (naive UTC), now when not given.

        Returns:
            The time to propose and how to say it, both None when now is a good time to send.
        """
        moment: datetime = now or naive_utc_now()
        send_at: datetime = send_policy_service.advance_into_window(moment, self.GOOD_SENDING_HOURS)
        if send_at == moment:
            return NotificationEmailSendTimeResponse()
        return NotificationEmailSendTimeResponse(
            suggested_send_at=send_at, suggested_label=self._send_time_label(send_at)
        )

    def latest_problem_photograph(
        self, db: Session, *, user_id: int, module_key: str, case_key: str
    ) -> NotificationProblemPhotograph | None:
        """
        The newest photograph the core took of a case's problem, for a module to show it elsewhere.

        Args:
            db: Active database session.
            user_id: The owner of the notifications.
            module_key: The module that raised them.
            case_key: The case, as the module keys it.

        Returns:
            The photograph, None when none of the owner's recent notifications of the module holds one.
        """
        stored_attachments = db.execute(
            select(Notification.attachments)
            .where(
                Notification.user_id == user_id,
                Notification.category == module_key,
                Notification.attachments.is_not(None),
            )
            .order_by(Notification.id.desc())
            .limit(self.PHOTOGRAPH_SEARCH_DEPTH)
        ).scalars()
        for attachments in stored_attachments:
            entry: _CaseScreenshots | None = _CaseScreenshots.read((attachments or {}).get(case_key))
            if entry is None or entry.status != "ready" or entry.started_at is None:
                continue
            for item in entry.items:
                url: object = item.get("url")
                full_url: object = item.get("full_url")
                if item.get("view") == "problem" and isinstance(url, str):
                    return NotificationProblemPhotograph(
                        url=url, full_url=full_url if isinstance(full_url, str) else None, taken_at=entry.started_at
                    )
        return None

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
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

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
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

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
        self,
        case: NotificationCase,
        screenshots: NotificationScreenshotsOut,
        decision: object,
        scheduled_statuses: dict[int, str],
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
            email=self._email_out(case, decision, scheduled_statuses),
        )

    def _email_out(
        self, case: NotificationCase, decision: object, scheduled_statuses: dict[int, str]
    ) -> NotificationEmailOut | None:
        """
        Where a case's email stands: what the module says, then the owner's answer kept on the notification.

        An email planned for later reads as planned while the worker has not given up on it; once it failed or was
        cancelled, the case offers to write again.
        """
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
        scheduled_email_id: int | None = self._scheduled_email_id(stored)
        is_still_planned: bool = scheduled_statuses.get(scheduled_email_id or 0) in (
            ScheduledEmailStatus.PENDING.value,
            ScheduledEmailStatus.SENDING.value,
        )
        if is_still_planned and isinstance(stored.get("label"), str):
            return NotificationEmailOut(status="scheduled", recipient_email=recipient, sent_label=str(stored["label"]))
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
    def _forget_decision(db: Session, row: Notification, case_key: str) -> None:
        """Drop the owner's answer on a case, which then waits for one again."""
        decisions: dict[str, Any] = dict(row.decisions or {})
        if decisions.pop(case_key, None) is not None:
            row.decisions = decisions or None
            db.commit()

    def _call_off_planned_email(self, db: Session, row: Notification, case_key: str) -> None:
        """Cancel the email planned on a case, when there is one, unless it already left or is leaving."""
        scheduled_email_id: int | None = self._scheduled_email_id(dict(row.decisions or {}).get(case_key))
        scheduled: ScheduledEmail | None = db.get(ScheduledEmail, scheduled_email_id) if scheduled_email_id else None
        if scheduled is None or scheduled.status == ScheduledEmailStatus.CANCELLED.value:
            return
        if scheduled.status == ScheduledEmailStatus.SENDING.value:
            raise NotificationActionError("Le mail est en train de partir.")
        if not scheduled_email_service.cancel(db, row.user_id, scheduled.id):
            raise NotificationActionError("Le mail est déjà parti.")

    async def _draft_events(
        self,
        recipient: NotificationEmailDraftRecipient,
        writing: _EmailDraftWriting | None,
        kept_draft: dict[str, Any] | None,
    ) -> AsyncIterator[NotificationEmailDraftEvent]:
        """Who the email goes to, then the writing followed, or straight away the email already written."""
        yield recipient
        if writing is not None:
            async for event in writing.follow():
                yield event
            return
        draft: dict[str, Any] = kept_draft or {}
        yield NotificationEmailDraftResponse(
            recipient_email=recipient.recipient_email,
            recipient_name=recipient.recipient_name,
            subject=str(draft.get("subject") or ""),
            body=str(draft.get("body") or ""),
            is_written_by_model=draft.get("is_written_by_model") is True,
            signature_name=recipient.signature_name,
        )

    def _start_draft_writing(
        self,
        notification_id: int,
        case_key: str,
        brief: ProspectEmailBrief,
        recipient: NotificationEmailDraftRecipient,
    ) -> _EmailDraftWriting:
        """Have Claude write a case's email in the background, followed by the drawers."""
        writing: _EmailDraftWriting = _EmailDraftWriting()
        self._draft_writings[(notification_id, case_key)] = writing
        task: asyncio.Task[None] = asyncio.get_running_loop().create_task(
            self._write_draft(writing, notification_id, case_key, brief, recipient)
        )
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)
        return writing

    async def _write_draft(
        self,
        writing: _EmailDraftWriting,
        notification_id: int,
        case_key: str,
        brief: ProspectEmailBrief,
        recipient: NotificationEmailDraftRecipient,
    ) -> None:
        """Write a case's email, keep it on the notification, then hand it to the drawers."""
        try:
            written: ProspectEmailWriting = await prospect_email_writer.write(brief, on_progress=writing.show)
            draft: dict[str, Any] = {
                "subject": written.email.subject,
                "body": written.email.body,
                "is_written_by_model": written.is_written_by_model,
                "written_at": naive_utc_now().isoformat(),
            }
            await asyncio.to_thread(self._store_draft, notification_id, case_key, draft)
            await writing.finish(
                NotificationEmailDraftResponse(
                    recipient_email=recipient.recipient_email,
                    recipient_name=recipient.recipient_name,
                    subject=written.email.subject,
                    body=written.email.body,
                    is_written_by_model=written.is_written_by_model,
                    signature_name=recipient.signature_name,
                )
            )
        except Exception:
            logger.warning(
                "[NotificationDetail] the email of %s %s was not written", notification_id, case_key, exc_info=True
            )
            await writing.finish(NotificationEmailDraftFailure(detail=_DRAFT_FAILURE))
        finally:
            self._draft_writings.pop((notification_id, case_key), None)

    def _store_draft(self, notification_id: int, case_key: str, draft: dict[str, Any]) -> None:
        """Keep a case's email on its notification (own session)."""
        with SessionLocal() as db:
            row: Notification | None = db.get(Notification, notification_id)
            if row is not None:
                self._keep_draft(db, row, case_key, draft)

    def _schedule_email(
        self,
        db: Session,
        row: Notification,
        module: ProductModule,
        case_key: str,
        *,
        subject: str,
        body: str,
        send_at: datetime,
    ) -> str:
        """Plan a case's email for later; the module is asked now whether it may leave at all."""
        request: NotificationEmailRequest = module.notification_email_request(db, self.stored(row), case_key)
        try:
            scheduled: ScheduledEmail = scheduled_email_service.schedule_notification_email(
                db,
                user_id=row.user_id,
                notification_id=row.id,
                case_key=case_key,
                recipient_email=request.recipient_email,
                subject=subject,
                body_text=body,
                scheduled_at=send_at,
            )
        except ScheduledEmailError as error:
            raise NotificationActionError(str(error)) from error
        scheduled_label: str = (
            f"Mail à {request.recipient_email} programmé pour {self._send_time_label(scheduled.scheduled_at)}"
        )
        self._keep_draft(
            db, row, case_key, {**(self._kept_draft(row, case_key) or {}), "subject": subject, "body": body}
        )
        self._record_decision(
            db,
            row,
            case_key,
            {
                "decision": _SCHEDULED,
                "at": naive_utc_now().isoformat(),
                "label": scheduled_label,
                "scheduled_email_id": scheduled.id,
            },
        )
        return scheduled_label

    def _scheduled_email_statuses(self, db: Session, decisions: dict[str, Any]) -> dict[int, str]:
        """The status of each email planned on a notification's cases, by planned email."""
        scheduled_email_ids: list[int] = [
            scheduled_email_id
            for scheduled_email_id in (self._scheduled_email_id(decision) for decision in decisions.values())
            if scheduled_email_id is not None
        ]
        if not scheduled_email_ids:
            return {}
        rows = db.execute(
            select(ScheduledEmail.id, ScheduledEmail.status).where(ScheduledEmail.id.in_(scheduled_email_ids))
        ).all()
        return dict(rows)

    @staticmethod
    def _scheduled_email_id(decision: object) -> int | None:
        """The planned email a case's decision points to, None when the case's email is not planned."""
        if not isinstance(decision, dict) or decision.get("decision") != _SCHEDULED:  # pyright: ignore[reportUnknownMemberType]
            return None
        scheduled_email_id: object = decision.get("scheduled_email_id")  # pyright: ignore[reportUnknownMemberType]
        return scheduled_email_id if isinstance(scheduled_email_id, int) else None

    @staticmethod
    def _send_time_label(send_at: datetime) -> str:
        """A send time as the owner reads it, on the clock of France: « lundi 30 novembre à 9 h »."""
        local_time: datetime = send_at.replace(tzinfo=UTC).astimezone(ZoneInfo(SENDER_TIMEZONE))
        weekday: str = FrenchDateFormatter.WEEKDAYS[local_time.weekday()]
        minutes: str = f"{local_time.minute:02d}" if local_time.minute else ""
        return f"{weekday} {FrenchDateFormatter.day_month(local_time)} à {local_time.hour} h {minutes}".rstrip()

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
