"""
The photographs of a product module's case: its site on a computer and on a phone (its page with the problem framed in
view, when the module builds one), and its problem on the page the module builds, all taken through PageSpeed Insights.

A case has one set of photographs, kept in ``module_case_screenshots``: its notifications and the module's own page
of it (a site's sheet) all show that set, with the date it was taken. It is taken when the case is first told or
opened, and again only when the site or its problem changed or its version is older; a photograph of the problem that
did not change is then kept as it is. The notifications raised before that rule keep the photographs taken for them,
purged with them.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, ClassVar

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.clock import naive_utc_now
from core.database import SessionLocal
from core.product_modules.contract import ProductModule
from core.product_modules.notification_detail import NotificationProblemPhotograph, NotificationProblemView
from core.product_modules.registry import product_module_registry
from models.module_case_screenshots import ModuleCaseScreenshots
from schemas.notification import NotificationScreenshotOut, NotificationScreenshotsOut
from services.r2_storage_service import r2_storage
from services.site_screenshot_service import (
    ScreenshotFolder,
    SiteScreenshot,
    SiteScreenshotError,
    site_screenshot_service,
)

logger = logging.getLogger(__name__)

_VIEW_LABELS: dict[str, str] = {"problem": "Le problème", "desktop": "Sur ordinateur", "mobile": "Sur téléphone"}


@dataclass(frozen=True)
class CaseScreenshots:
    """
    The photographs of a case as they are stored, on a notification or on the module's page of the case.

    Attributes:
        status: ``pending``, ``ready`` or ``failed``.
        website_url: The site photographed.
        started_at: When the photographs were asked for.
        items: Each photograph: its view, label, addresses and bucket keys, and the date it was taken for the
            photograph of a problem kept from an earlier set.
        failure: Why none could be taken, when they failed.
        version: The version of the photographs; an older one of a case with a problem is taken again.
    """

    status: str
    website_url: str
    started_at: datetime | None
    items: list[dict[str, Any]]
    failure: str | None
    version: int

    @classmethod
    def read(cls, stored: object) -> CaseScreenshots | None:
        """
        Read the photographs of a case back.

        Args:
            stored: What was stored for the case.

        Returns:
            The photographs, None when there are none or they cannot be read.
        """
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

    def bucket_keys(self) -> list[str]:
        """
        Every bucket key of the photographs, to delete them.

        Returns:
            The keys.
        """
        return [
            str(item[name]) for item in self.items for name in ("key", "full_key") if isinstance(item.get(name), str)
        ]

    def screenshots_to_show(self) -> list[NotificationScreenshotOut]:
        """
        The photographs as a page shows them.

        Returns:
            Each photograph that can be shown, in the stored order.
        """
        shown_items: list[NotificationScreenshotOut] = []
        for item in self.items:
            view: object = item.get("view")
            url: object = item.get("url")
            if view not in _VIEW_LABELS or not isinstance(url, str):
                continue
            label: object = item.get("label")
            full_url: object = item.get("full_url")
            shown_items.append(
                NotificationScreenshotOut(
                    view="problem" if view == "problem" else "desktop" if view == "desktop" else "mobile",
                    label=label if isinstance(label, str) and label else _VIEW_LABELS[str(view)],
                    url=url,
                    full_url=full_url if isinstance(full_url, str) else None,
                )
            )
        return shown_items

    def problem_photograph(self) -> NotificationProblemPhotograph | None:
        """
        The photograph of the case's problem, there too while the other photographs are taken again.

        Returns:
            The photograph, None when the photographs hold none of the problem.
        """
        item: dict[str, Any] | None = self._problem_item()
        if item is None or self.started_at is None:
            return None
        full_url: object = item.get("full_url")
        label: object = item.get("label")
        taken_at: object = item.get("taken_at")
        return NotificationProblemPhotograph(
            url=str(item["url"]),
            full_url=full_url if isinstance(full_url, str) else None,
            taken_at=datetime.fromisoformat(taken_at) if isinstance(taken_at, str) else self.started_at,
            label=label if isinstance(label, str) else None,
        )

    def problem_item_to_keep(self) -> dict[str, Any] | None:
        """
        The photograph of the case's problem as the next set keeps it, with the date it was taken.

        Returns:
            The stored photograph, None when there is none.
        """
        photograph: NotificationProblemPhotograph | None = self.problem_photograph()
        item: dict[str, Any] | None = self._problem_item()
        if photograph is None or item is None:
            return None
        return {**item, "taken_at": photograph.taken_at.isoformat()}

    def shows(self, problem_view: NotificationProblemView | None) -> bool:
        """
        Whether the photographs show a problem as it is asked for.

        Args:
            problem_view: The problem to photograph, None when the case shows none.

        Returns:
            True when they hold the photograph of that very problem, or none when none is asked for.
        """
        photograph: NotificationProblemPhotograph | None = self.problem_photograph()
        if photograph is None or problem_view is None:
            return photograph is None and problem_view is None
        return photograph.label == problem_view.label

    def _problem_item(self) -> dict[str, Any] | None:
        """The stored photograph of the case's problem, None when there is none."""
        return next(
            (item for item in self.items if item.get("view") == "problem" and isinstance(item.get("url"), str)), None
        )

    def age(self, now: datetime) -> timedelta | None:
        """
        How long ago the photographs were asked for.

        Args:
            now: The current time (naive UTC).

        Returns:
            The time since, None when it is not known.
        """
        return now - self.started_at if self.started_at is not None else None


class CaseScreenshotsService:
    """Takes the photographs of a module's cases, and keeps those of the module's own pages of them."""

    CAPTURE_VERSION: ClassVar[int] = 5
    PROBLEM_PHOTOGRAPH_SAME_SINCE_VERSION: ClassVar[int] = 4
    CONCURRENT_CAPTURES: ClassVar[int] = 2
    PENDING_STALE_AFTER: ClassVar[timedelta] = timedelta(minutes=6)
    FAILURE_RETRIED_AFTER: ClassVar[timedelta] = timedelta(hours=1)
    PAGE_SCREENSHOTS_KEPT_FOR: ClassVar[timedelta] = timedelta(days=90)
    _CAPTURE_POLL_SECONDS: ClassVar[float] = 1.0

    def __init__(self) -> None:
        self._background_tasks: set[asyncio.Task[None]] = set()
        self._capture_slots: asyncio.Semaphore | None = None
        self._pages_being_photographed: set[tuple[int, str, str]] = set()

    @classmethod
    def pending_entry(cls, website_url: str, kept_problem_item: dict[str, Any] | None = None) -> dict[str, Any]:
        """
        The photographs of a case to store while they are being taken.

        Args:
            website_url: The site photographed.
            kept_problem_item: The photograph of the problem kept from the previous set, if any.

        Returns:
            The entry, marked as being taken now.
        """
        return {
            "status": "pending",
            "version": cls.CAPTURE_VERSION,
            "website_url": website_url,
            "started_at": naive_utc_now().isoformat(),
            "items": [kept_problem_item] if kept_problem_item is not None else [],
        }

    async def take(
        self,
        *,
        module_key: str,
        website_url: str,
        problem_view: NotificationProblemView | None,
        folder: ScreenshotFolder,
        kept_problem_item: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Photograph a case's site on a computer and on a phone, and its problem first when its module shows one.

        Args:
            module_key: The module of the case, which builds the page of its problem.
            website_url: The site to photograph.
            problem_view: The problem to photograph, None when the case shows none.
            folder: Where the photographs are filed.
            kept_problem_item: The photograph of the problem kept from the previous set, which is then not taken again.

        Returns:
            The photographs to store: ready, or failed with the reason.
        """
        started_at: str = naive_utc_now().isoformat()
        problem_view_to_photograph: NotificationProblemView | None = problem_view if kept_problem_item is None else None
        async with self._slots():
            site_outcome, problem_screenshot = await asyncio.gather(
                self._take_site(module_key, website_url, problem_view, folder),
                self._take_problem(module_key, website_url, problem_view_to_photograph, folder),
                return_exceptions=True,
            )
        items: list[dict[str, Any]] = [kept_problem_item] if kept_problem_item is not None else []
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
                logger.warning("[CaseScreenshots] screenshots of %s failed: %r", website_url, site_outcome)
        return entry

    async def page_screenshots(
        self,
        db: Session,
        *,
        user_id: int,
        module_key: str,
        case_key: str,
        website_url: str,
        problem_view: NotificationProblemView | None,
    ) -> NotificationScreenshotsOut:
        """
        The one set of photographs of a case, taken in the background when it is needed.

        They are taken again when the site or its problem changed, and after a failure or a lost capture; a failure
        is not retried within the hour.

        Args:
            db: Active database session.
            user_id: The owner of the case.
            module_key: The module of the case.
            case_key: The case, keyed as on its notifications.
            website_url: The site to photograph.
            problem_view: The problem to photograph, None when the case shows none today.

        Returns:
            The photographs, or that they are being taken, or why none could be.
        """
        row: ModuleCaseScreenshots | None = self._page_row(db, user_id, module_key, case_key)
        entry: CaseScreenshots | None = CaseScreenshots.read(row.entry) if row is not None else None
        now: datetime = naive_utc_now()
        if row is not None:
            row.updated_at = now
            db.commit()
        page_key: tuple[int, str, str] = (user_id, module_key, case_key)
        if page_key in self._pages_being_photographed:
            return NotificationScreenshotsOut(status="pending")
        kept: NotificationScreenshotsOut | None = (
            self._kept_page_screenshots(entry, website_url, problem_view, now) if entry is not None else None
        )
        if kept is not None:
            return kept
        await self._start_page_capture(user_id, module_key, case_key, website_url, problem_view)
        return NotificationScreenshotsOut(status="pending")

    def page_problem_photograph(
        self,
        db: Session,
        *,
        user_id: int,
        module_key: str,
        case_key: str,
        problem_view: NotificationProblemView | None = None,
    ) -> NotificationProblemPhotograph | None:
        """
        The photograph of a case's problem kept for the module's own page of it.

        Args:
            db: Active database session.
            user_id: The owner of the case.
            module_key: The module of the case.
            case_key: The case.
            problem_view: The problem asked for, None for the photograph whatever it shows.

        Returns:
            The photograph, None when the page holds none, or none of that problem.
        """
        row: ModuleCaseScreenshots | None = self._page_row(db, user_id, module_key, case_key)
        return self.photograph_showing(CaseScreenshots.read(row.entry) if row is not None else None, problem_view)

    @classmethod
    def photograph_showing(
        cls, entry: CaseScreenshots | None, problem_view: NotificationProblemView | None
    ) -> NotificationProblemPhotograph | None:
        """
        The photograph of the problem that photographs hold.

        Args:
            entry: The photographs of a case, None when there are none.
            problem_view: The problem asked for, None for the photograph whatever it shows.

        Returns:
            The photograph; when a problem is asked for, only one of that very problem taken as they are today.
        """
        if entry is None:
            return None
        if problem_view is None:
            return entry.problem_photograph()
        is_of_that_problem: bool = entry.version >= cls.PROBLEM_PHOTOGRAPH_SAME_SINCE_VERSION and entry.shows(
            problem_view
        )
        return entry.problem_photograph() if is_of_that_problem else None

    def has_page_screenshots(self, db: Session, *, user_id: int, module_key: str, case_key: str) -> bool:
        """
        Whether a case already has its set of photographs, taken or being taken.

        Args:
            db: Active database session.
            user_id: The owner of the case.
            module_key: The module of the case.
            case_key: The case.

        Returns:
            True once photographs were asked for the case.
        """
        return self._page_row(db, user_id, module_key, case_key) is not None

    async def problem_photograph_now(
        self,
        db: Session,
        *,
        user_id: int,
        module_key: str,
        case_key: str,
        website_url: str,
        problem_view: NotificationProblemView,
        patience: timedelta,
    ) -> NotificationProblemPhotograph | None:
        """
        The photograph of a case's problem, taken on the spot when the case holds none of that problem yet.

        The database connection is given back while the photograph is taken; a capture already running is waited
        for rather than started twice.

        Args:
            db: Active database session.
            user_id: The owner of the case.
            module_key: The module of the case.
            case_key: The case.
            website_url: The site photographed.
            problem_view: The problem to photograph.
            patience: How long to wait for the photograph at most.

        Returns:
            The photograph, None when it could not be taken in that time.
        """
        stored_photograph: NotificationProblemPhotograph | None = self._read_stored_problem_photograph(
            db, user_id, module_key, case_key, website_url, problem_view
        )
        if stored_photograph is not None:
            return stored_photograph
        db.commit()
        page_key: tuple[int, str, str] = (user_id, module_key, case_key)
        if page_key not in self._pages_being_photographed:
            await self._start_page_capture(user_id, module_key, case_key, website_url, problem_view)
        loop: asyncio.AbstractEventLoop = asyncio.get_running_loop()
        deadline: float = loop.time() + patience.total_seconds()
        while page_key in self._pages_being_photographed and loop.time() < deadline:
            await asyncio.sleep(self._CAPTURE_POLL_SECONDS)
        db.expire_all()
        return self._read_stored_problem_photograph(db, user_id, module_key, case_key, website_url, problem_view)

    def purge_unopened_pages(self) -> None:
        """Delete the photographs of the cases whose page was not opened for 90 days, and their files (never raises)."""
        cutoff: datetime = naive_utc_now() - self.PAGE_SCREENSHOTS_KEPT_FOR
        try:
            with SessionLocal() as db:
                rows: list[ModuleCaseScreenshots] = list(
                    db.execute(select(ModuleCaseScreenshots).where(ModuleCaseScreenshots.updated_at < cutoff))
                    .scalars()
                    .all()
                )
                bucket_keys: list[str] = [key for row in rows for key in self._bucket_keys_of(row.entry)]
                for row in rows:
                    db.delete(row)
                db.commit()
            if bucket_keys and r2_storage.is_configured():
                r2_storage.delete_many(bucket_keys)
        except Exception as exc:
            logger.warning("[CaseScreenshots] purge failed: %s", exc)

    def _kept_page_screenshots(
        self,
        entry: CaseScreenshots,
        website_url: str,
        problem_view: NotificationProblemView | None,
        now: datetime,
    ) -> NotificationScreenshotsOut | None:
        """The photographs of a page to show as they are, None when they must be taken again."""
        age: timedelta | None = entry.age(now)
        is_recent_attempt: bool = age is not None and age < self.FAILURE_RETRIED_AFTER
        is_older_photograph_of_a_problem: bool = entry.version < self.CAPTURE_VERSION and problem_view is not None
        if entry.website_url != website_url or is_older_photograph_of_a_problem:
            return None
        if entry.status == "pending":
            is_still_running: bool = age is not None and age < self.PENDING_STALE_AFTER
            return NotificationScreenshotsOut(status="pending") if is_still_running else None
        if entry.status == "failed":
            return NotificationScreenshotsOut(status="failed", failure=entry.failure) if is_recent_attempt else None
        if entry.shows(problem_view) or is_recent_attempt:
            return NotificationScreenshotsOut(
                status="ready", items=entry.screenshots_to_show(), taken_at=entry.started_at
            )
        return None

    def _read_stored_problem_photograph(
        self,
        db: Session,
        user_id: int,
        module_key: str,
        case_key: str,
        website_url: str,
        problem_view: NotificationProblemView,
    ) -> NotificationProblemPhotograph | None:
        """The photograph kept of a case's problem as it is today, None when the set holds none or another's."""
        row: ModuleCaseScreenshots | None = self._page_row(db, user_id, module_key, case_key)
        entry: CaseScreenshots | None = CaseScreenshots.read(row.entry) if row is not None else None
        if entry is None or entry.website_url != website_url:
            return None
        return self.photograph_showing(entry, problem_view)

    async def _start_page_capture(
        self,
        user_id: int,
        module_key: str,
        case_key: str,
        website_url: str,
        problem_view: NotificationProblemView | None,
    ) -> None:
        """
        Mark a page's photographs as being taken and take them in the background, keeping the photograph of its problem
        while it is still that of the problem asked for.
        """
        page_key: tuple[int, str, str] = (user_id, module_key, case_key)
        self._pages_being_photographed.add(page_key)
        try:
            kept_problem_item: dict[str, Any] | None = await asyncio.to_thread(
                self._problem_item_to_keep, user_id, module_key, case_key, website_url, problem_view
            )
            previous_keys: list[str] = await asyncio.to_thread(
                self._store_page_entry,
                user_id,
                module_key,
                case_key,
                self.pending_entry(website_url, kept_problem_item),
            )
        except Exception:
            self._pages_being_photographed.discard(page_key)
            raise
        task: asyncio.Task[None] = asyncio.get_running_loop().create_task(
            self._take_for_page(
                user_id, module_key, case_key, website_url, problem_view, previous_keys, kept_problem_item
            )
        )
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

    async def _take_for_page(
        self,
        user_id: int,
        module_key: str,
        case_key: str,
        website_url: str,
        problem_view: NotificationProblemView | None,
        previous_keys: list[str],
        kept_problem_item: dict[str, Any] | None,
    ) -> None:
        """Take a page's photographs, keep them, then delete the files of the photographs they replace."""
        try:
            folder: ScreenshotFolder = ScreenshotFolder(
                path=r2_storage.case_screenshots_folder(module_key, user_id), case_key=case_key
            )
            entry: dict[str, Any] = await self.take(
                module_key=module_key,
                website_url=website_url,
                problem_view=problem_view,
                folder=folder,
                kept_problem_item=kept_problem_item,
            )
            await asyncio.to_thread(self._store_page_entry, user_id, module_key, case_key, entry)
            if previous_keys:
                await asyncio.to_thread(r2_storage.delete_many, previous_keys)
        except Exception:
            logger.warning(
                "[CaseScreenshots] the page of %s %s was not photographed", module_key, case_key, exc_info=True
            )
        finally:
            self._pages_being_photographed.discard((user_id, module_key, case_key))

    def _store_page_entry(self, user_id: int, module_key: str, case_key: str, entry: dict[str, Any]) -> list[str]:
        """
        Keep a page's photographs (own session).

        Returns:
            The bucket keys of the photographs this entry replaces.
        """
        with SessionLocal() as db:
            row: ModuleCaseScreenshots | None = self._page_row(db, user_id, module_key, case_key)
            replaced_keys: list[str] = self._bucket_keys_of(row.entry) if row is not None else []
            if row is None:
                row = ModuleCaseScreenshots(user_id=user_id, module_key=module_key, case_key=case_key, entry=entry)
                db.add(row)
            else:
                row.entry = entry
            row.updated_at = naive_utc_now()
            db.commit()
        kept_keys: set[str] = set(self._bucket_keys_of(entry))
        return [key for key in replaced_keys if key not in kept_keys]

    def _problem_item_to_keep(
        self,
        user_id: int,
        module_key: str,
        case_key: str,
        website_url: str,
        problem_view: NotificationProblemView | None,
    ) -> dict[str, Any] | None:
        """The stored photograph of a page's problem when it is still that of the problem asked for (own session)."""
        if problem_view is None:
            return None
        with SessionLocal() as db:
            row: ModuleCaseScreenshots | None = self._page_row(db, user_id, module_key, case_key)
            entry: CaseScreenshots | None = CaseScreenshots.read(row.entry) if row is not None else None
        if entry is None or entry.website_url != website_url or self.photograph_showing(entry, problem_view) is None:
            return None
        return entry.problem_item_to_keep()

    @staticmethod
    def _bucket_keys_of(stored: object) -> list[str]:
        """The bucket keys of stored photographs, none when they cannot be read."""
        entry: CaseScreenshots | None = CaseScreenshots.read(stored)
        return entry.bucket_keys() if entry is not None else []

    @staticmethod
    def _page_row(db: Session, user_id: int, module_key: str, case_key: str) -> ModuleCaseScreenshots | None:
        """The stored photographs of a page, None when none were ever asked for."""
        return db.execute(
            select(ModuleCaseScreenshots).where(
                ModuleCaseScreenshots.user_id == user_id,
                ModuleCaseScreenshots.module_key == module_key,
                ModuleCaseScreenshots.case_key == case_key,
            )
        ).scalar_one_or_none()

    async def _take_site(
        self,
        module_key: str,
        website_url: str,
        problem_view: NotificationProblemView | None,
        folder: ScreenshotFolder,
    ) -> list[SiteScreenshot]:
        """
        The photographs of a case's site, on its page with the problem framed in view when its module builds one.

        Raises:
            SiteScreenshotError: Neither view of the site could be taken.
        """
        return await site_screenshot_service.capture(
            website_url,
            folder=folder,
            framed_page_html=await self._site_page_of(module_key, website_url, problem_view),
        )

    @staticmethod
    async def _site_page_of(
        module_key: str, website_url: str, problem_view: NotificationProblemView | None
    ) -> str | None:
        """The page of a case's site with its problem in view, as its module builds it; None when it builds none."""
        module: ProductModule | None = product_module_registry.get(module_key)
        if problem_view is None or module is None:
            return None
        try:
            return await module.notification_site_page(website_url, problem_view)
        except Exception:
            logger.warning(
                "[CaseScreenshots] the page of %s with its problem was not built", website_url, exc_info=True
            )
            return None

    async def _take_problem(
        self,
        module_key: str,
        website_url: str,
        problem_view: NotificationProblemView | None,
        folder: ScreenshotFolder,
    ) -> SiteScreenshot | None:
        """The photograph of a case's problem, on the page its module builds; None when there is none to take."""
        module: ProductModule | None = product_module_registry.get(module_key)
        if problem_view is None or module is None:
            return None
        try:
            page_html: str | None = await module.notification_problem_page(website_url, problem_view)
            if not page_html:
                return None
            return await site_screenshot_service.capture_page(page_html, folder=folder)
        except Exception:
            logger.warning("[CaseScreenshots] the problem of %s could not be photographed", website_url, exc_info=True)
            return None

    @staticmethod
    def _stored_item(screenshot: SiteScreenshot, label: str | None) -> dict[str, Any]:
        """A photograph as the photographs of a case keep it."""
        return {
            "view": screenshot.view,
            "label": label,
            "url": screenshot.url,
            "full_url": screenshot.full_url,
            "key": screenshot.key,
            "full_key": screenshot.full_key,
        }

    def _slots(self) -> asyncio.Semaphore:
        """The captures allowed at the same time, made on the running loop."""
        if self._capture_slots is None:
            self._capture_slots = asyncio.Semaphore(self.CONCURRENT_CAPTURES)
        return self._capture_slots


case_screenshots_service = CaseScreenshotsService()
