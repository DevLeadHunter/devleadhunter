"""The photographs a product module's own page of a case shows (a site's sheet), next to those of its notifications."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import timedelta
from typing import Any, ClassVar

import pytest
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

import services.case_screenshots_service as case_screenshots_module
from core.clock import naive_utc_now
from core.product_modules.contract import ProductModule
from core.product_modules.notification_detail import NotificationProblemPhotograph, NotificationProblemView
from core.product_modules.registry import product_module_registry
from models.module_case_screenshots import ModuleCaseScreenshots
from models.notification import Notification
from models.user import User
from services.case_screenshots_service import CaseScreenshotsService
from services.notification_detail_service import NotificationDetailService
from services.r2_storage_service import r2_storage
from services.site_screenshot_service import (
    ScreenshotFolder,
    SiteScreenshot,
    SiteScreenshotError,
    SiteScreenshotService,
)

_WEBSITE: str = "https://www.entreprise.test/"
_CASE_KEY: str = "site-7"
_MODULE_KEY: str = "fake-module"
_PROBLEM: NotificationProblemView = NotificationProblemView(
    label="Ce qui est caché dans la page d’accueil", data={"point_key": "hacked"}
)


class _FakeModule(ProductModule):
    """A product module whose cases are sites, one of them hacked."""

    key: ClassVar[str] = _MODULE_KEY
    label: ClassVar[str] = "Module factice"

    async def notification_problem_page(self, website_url: str, problem_view: NotificationProblemView) -> str | None:
        return "<html><body><section>Liens cachés</section></body></html>"


@pytest.fixture
def fake_module() -> Iterator[_FakeModule]:
    """The fake module, installed on the core's registry."""
    module: _FakeModule = _FakeModule()
    product_module_registry.use([module])
    yield module
    product_module_registry.use([])


@pytest.fixture
def owner(db: Session) -> User:
    """The owner of the cases."""
    user = User(name="Camille Martin", email="owner@example.com", hashed_password="x", role="USER")
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def service(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> CaseScreenshotsService:
    """A fresh service whose own sessions open on the test's database."""
    monkeypatch.setattr(case_screenshots_module, "SessionLocal", sessionmaker(bind=engine))
    return CaseScreenshotsService()


@pytest.fixture
def deleted_files(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The bucket, configured, which only records the files it is asked to delete."""
    deleted: list[str] = []
    monkeypatch.setattr(r2_storage, "is_configured", lambda: True)
    monkeypatch.setattr(r2_storage, "delete_many", deleted.extend)
    return deleted


_FRAMED_PAGE: str = '<div data-problem-frame="Caché aux visiteurs">Liens cachés</div>'


@pytest.fixture
def folders_photographed(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Captures that always succeed, without Google or the bucket; returns the folder of each capture of a site."""
    folders: list[str] = []

    async def capture(
        _self: SiteScreenshotService, website_url: str, *, folder: ScreenshotFolder, framed_page_html: str | None = None
    ) -> list[SiteScreenshot]:
        folders.append(folder.path)
        return [
            SiteScreenshot(
                view="desktop",
                url=f"https://bucket.example/{len(folders)}/{folder.case_key}-desktop.webp",
                full_url=None,
                key=f"{folder.path}/{len(folders)}/{folder.case_key}-desktop.webp",
                full_key=None,
            )
        ]

    async def capture_page(_self: SiteScreenshotService, page_html: str, *, folder: ScreenshotFolder) -> SiteScreenshot:
        return SiteScreenshot(
            view="problem",
            url=f"https://bucket.example/{len(folders)}/{folder.case_key}-problem.webp",
            full_url=None,
            key=f"{folder.path}/{len(folders)}/{folder.case_key}-problem.webp",
            full_key=None,
        )

    monkeypatch.setattr(SiteScreenshotService, "capture", capture)
    monkeypatch.setattr(SiteScreenshotService, "capture_page", capture_page)
    return folders


def _page(
    service: CaseScreenshotsService, db: Session, owner: User, problem_view: NotificationProblemView | None = None
) -> dict[str, Any]:
    """What the page shows when it is opened, once the photographs it started meanwhile are taken."""

    async def run() -> dict[str, Any]:
        shown = await service.page_screenshots(
            db,
            user_id=owner.id,
            module_key=_MODULE_KEY,
            case_key=_CASE_KEY,
            website_url=_WEBSITE,
            problem_view=problem_view,
        )
        await asyncio.gather(*list(service._background_tasks))  # pyright: ignore[reportPrivateUsage]
        return shown.model_dump()

    return asyncio.run(run())


def _age_the_photographs(db: Session, age: timedelta) -> None:
    """Move the photographs of the page back in time."""
    row: ModuleCaseScreenshots = db.query(ModuleCaseScreenshots).one()
    db.refresh(row)
    row.entry = {**row.entry, "started_at": (naive_utc_now() - age).isoformat()}
    db.commit()


@pytest.mark.usefixtures("fake_module", "deleted_files")
class TestThePhotographsOfACasePage:
    def test_the_first_opening_takes_them_in_the_module_s_folder_and_the_next_one_shows_them(
        self, service: CaseScreenshotsService, db: Session, owner: User, folders_photographed: list[str]
    ) -> None:
        first: dict[str, Any] = _page(service, db, owner, _PROBLEM)
        second: dict[str, Any] = _page(service, db, owner, _PROBLEM)

        assert first == {"status": "pending", "items": [], "failure": None, "taken_at": None}
        assert (second["status"], second["taken_at"] is not None) == ("ready", True)
        assert [(item["view"], item["label"]) for item in second["items"]] == [
            ("problem", "Ce qui est caché dans la page d’accueil"),
            ("desktop", "Sur ordinateur"),
        ]
        assert folders_photographed == [f"images/cases/{_MODULE_KEY}/{owner.id}"]

    def test_they_are_kept_as_long_as_the_site_and_its_problem_stay_the_same(
        self,
        service: CaseScreenshotsService,
        db: Session,
        owner: User,
        folders_photographed: list[str],
        deleted_files: list[str],
    ) -> None:
        _page(service, db, owner)
        _age_the_photographs(db, timedelta(days=40))
        forty_days_old: dict[str, Any] = _page(service, db, owner)

        assert forty_days_old["status"] == "ready"
        assert (len(folders_photographed), deleted_files) == (1, [])

    def test_the_photograph_of_the_problem_is_taken_on_the_spot_for_what_must_not_leave_without_it(
        self, service: CaseScreenshotsService, db: Session, owner: User, folders_photographed: list[str]
    ) -> None:
        async def photograph_twice() -> list[NotificationProblemPhotograph | None]:
            return [
                await service.problem_photograph_now(
                    db,
                    user_id=owner.id,
                    module_key=_MODULE_KEY,
                    case_key=_CASE_KEY,
                    website_url=_WEBSITE,
                    problem_view=_PROBLEM,
                    patience=timedelta(seconds=5),
                )
                for _ in range(2)
            ]

        first, second = asyncio.run(photograph_twice())

        assert first is not None and first.url.endswith(f"{_CASE_KEY}-problem.webp")
        assert second == first
        assert len(folders_photographed) == 1

    def test_a_problem_that_cannot_be_photographed_gives_no_photograph(
        self, service: CaseScreenshotsService, db: Session, owner: User, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def refuse(
            _self: SiteScreenshotService,
            website_url: str,
            *,
            folder: ScreenshotFolder,
            framed_page_html: str | None = None,
        ) -> list[SiteScreenshot]:
            raise SiteScreenshotError("Le site ne répond pas.")

        monkeypatch.setattr(SiteScreenshotService, "capture", refuse)

        photograph: NotificationProblemPhotograph | None = asyncio.run(
            service.problem_photograph_now(
                db,
                user_id=owner.id,
                module_key=_MODULE_KEY,
                case_key=_CASE_KEY,
                website_url=_WEBSITE,
                problem_view=_PROBLEM,
                patience=timedelta(seconds=5),
            )
        )

        assert photograph is None

    def test_a_problem_that_became_another_is_photographed_again(
        self, service: CaseScreenshotsService, db: Session, owner: User, folders_photographed: list[str]
    ) -> None:
        other_problem: NotificationProblemView = NotificationProblemView(
            label="Les articles publiés sur le site", data={"point_key": "hacked"}
        )

        async def photograph_now(problem_view: NotificationProblemView) -> NotificationProblemPhotograph | None:
            return await service.problem_photograph_now(
                db,
                user_id=owner.id,
                module_key=_MODULE_KEY,
                case_key=_CASE_KEY,
                website_url=_WEBSITE,
                problem_view=problem_view,
                patience=timedelta(seconds=5),
            )

        first: NotificationProblemPhotograph | None = asyncio.run(photograph_now(_PROBLEM))
        _age_the_photographs(db, timedelta(hours=2))
        shown_with_the_other: dict[str, Any] = _page(service, db, owner, other_problem)
        of_the_other: NotificationProblemPhotograph | None = asyncio.run(photograph_now(other_problem))

        assert first is not None and first.label == "Ce qui est caché dans la page d’accueil"
        assert shown_with_the_other["status"] == "pending"
        assert of_the_other is not None and of_the_other.label == "Les articles publiés sur le site"
        assert len(folders_photographed) == 2

    @pytest.mark.parametrize(
        ("problem_view", "reopened_status", "captures"), [(_PROBLEM, "pending", 2), (None, "ready", 1)]
    )
    def test_photographs_of_an_older_version_are_taken_again_only_for_a_problem(
        self,
        service: CaseScreenshotsService,
        db: Session,
        owner: User,
        folders_photographed: list[str],
        problem_view: NotificationProblemView | None,
        reopened_status: str,
        captures: int,
    ) -> None:
        _page(service, db, owner, problem_view)
        row: ModuleCaseScreenshots = db.query(ModuleCaseScreenshots).one()
        db.refresh(row)
        row.entry = {**row.entry, "version": CaseScreenshotsService.CAPTURE_VERSION - 1}
        db.commit()

        reopened: dict[str, Any] = _page(service, db, owner, problem_view)

        assert reopened["status"] == reopened_status
        assert len(folders_photographed) == captures

    def test_a_problem_photograph_of_the_previous_version_still_goes_with_an_email(
        self, service: CaseScreenshotsService, db: Session, owner: User, folders_photographed: list[str]
    ) -> None:
        _page(service, db, owner, _PROBLEM)
        row: ModuleCaseScreenshots = db.query(ModuleCaseScreenshots).one()
        db.refresh(row)
        row.entry = {**row.entry, "version": CaseScreenshotsService.PROBLEM_PHOTOGRAPH_SAME_SINCE_VERSION}
        db.commit()

        photograph: NotificationProblemPhotograph | None = asyncio.run(
            service.problem_photograph_now(
                db,
                user_id=owner.id,
                module_key=_MODULE_KEY,
                case_key=_CASE_KEY,
                website_url=_WEBSITE,
                problem_view=_PROBLEM,
                patience=timedelta(seconds=5),
            )
        )

        assert photograph is not None and photograph.url.endswith(f"{_CASE_KEY}-problem.webp")
        assert len(folders_photographed) == 1

    def test_a_new_set_keeps_the_photograph_of_a_problem_that_did_not_change_its_date_and_its_files(
        self,
        service: CaseScreenshotsService,
        db: Session,
        owner: User,
        folders_photographed: list[str],
        deleted_files: list[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        problem_pages_photographed: list[str] = []
        capture_page = SiteScreenshotService.capture_page

        async def counted_capture_page(
            _self: SiteScreenshotService, page_html: str, *, folder: ScreenshotFolder
        ) -> SiteScreenshot:
            problem_pages_photographed.append(page_html)
            return await capture_page(_self, page_html, folder=folder)

        def kept_photograph() -> NotificationProblemPhotograph | None:
            db.expire_all()
            return service.page_problem_photograph(
                db, user_id=owner.id, module_key=_MODULE_KEY, case_key=_CASE_KEY, problem_view=_PROBLEM
            )

        async def reopen() -> NotificationProblemPhotograph | None:
            await service.page_screenshots(
                db,
                user_id=owner.id,
                module_key=_MODULE_KEY,
                case_key=_CASE_KEY,
                website_url=_WEBSITE,
                problem_view=_PROBLEM,
            )
            while_taken: NotificationProblemPhotograph | None = kept_photograph()
            await asyncio.gather(*list(service._background_tasks))  # pyright: ignore[reportPrivateUsage]
            return while_taken

        monkeypatch.setattr(SiteScreenshotService, "capture_page", counted_capture_page)
        _page(service, db, owner, _PROBLEM)
        _age_the_photographs(db, timedelta(days=3))
        row: ModuleCaseScreenshots = db.query(ModuleCaseScreenshots).one()
        db.refresh(row)
        row.entry = {**row.entry, "version": CaseScreenshotsService.PROBLEM_PHOTOGRAPH_SAME_SINCE_VERSION}
        db.commit()
        before: NotificationProblemPhotograph | None = kept_photograph()

        while_taken: NotificationProblemPhotograph | None = asyncio.run(reopen())

        assert before is not None and while_taken == before and kept_photograph() == before
        assert (len(problem_pages_photographed), len(folders_photographed)) == (1, 2)
        assert len(deleted_files) == 1 and deleted_files[0].endswith(f"/1/{_CASE_KEY}-desktop.webp")

    @pytest.mark.parametrize(
        ("what_the_module_does", "framed_page"),
        [
            pytest.param("builds a page", _FRAMED_PAGE, id="builds a page"),
            pytest.param("builds none", None, id="builds none"),
            pytest.param("fails", None, id="fails"),
        ],
    )
    def test_the_site_is_photographed_on_the_page_its_module_built_with_the_problem_framed(
        self,
        service: CaseScreenshotsService,
        db: Session,
        owner: User,
        folders_photographed: list[str],
        monkeypatch: pytest.MonkeyPatch,
        what_the_module_does: str,
        framed_page: str | None,
    ) -> None:
        framed_pages_photographed: list[str | None] = []

        async def notification_site_page(
            _self: _FakeModule, website_url: str, problem_view: NotificationProblemView
        ) -> str | None:
            if what_the_module_does == "fails":
                raise RuntimeError("the site's home page could not be read")
            return _FRAMED_PAGE if what_the_module_does == "builds a page" else None

        async def capture(
            _self: SiteScreenshotService,
            website_url: str,
            *,
            folder: ScreenshotFolder,
            framed_page_html: str | None = None,
        ) -> list[SiteScreenshot]:
            framed_pages_photographed.append(framed_page_html)
            return []

        monkeypatch.setattr(_FakeModule, "notification_site_page", notification_site_page)
        monkeypatch.setattr(SiteScreenshotService, "capture", capture)

        _page(service, db, owner, _PROBLEM)

        assert framed_pages_photographed == [framed_page]

    def test_a_problem_that_appeared_is_photographed_but_not_twice_within_the_hour(
        self, service: CaseScreenshotsService, db: Session, owner: User, folders_photographed: list[str]
    ) -> None:
        _page(service, db, owner)
        within_the_hour: dict[str, Any] = _page(service, db, owner, _PROBLEM)
        _age_the_photographs(db, timedelta(hours=2))
        two_hours_later: dict[str, Any] = _page(service, db, owner, _PROBLEM)
        with_the_problem: dict[str, Any] = _page(service, db, owner, _PROBLEM)

        assert (within_the_hour["status"], two_hours_later["status"]) == ("ready", "pending")
        assert [item["view"] for item in with_the_problem["items"]] == ["problem", "desktop"]
        assert len(folders_photographed) == 2

    def test_a_failure_is_shown_for_an_hour_then_tried_again(
        self, service: CaseScreenshotsService, db: Session, owner: User, monkeypatch: pytest.MonkeyPatch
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
        _page(service, db, owner)
        failed: dict[str, Any] = _page(service, db, owner)
        _age_the_photographs(db, timedelta(hours=2))
        tried_again: dict[str, Any] = _page(service, db, owner)

        assert failed == {"status": "failed", "items": [], "failure": "Le site ne répond pas.", "taken_at": None}
        assert tried_again["status"] == "pending"
        assert attempts == [_WEBSITE, _WEBSITE]

    def test_the_photograph_of_the_problem_is_the_newest_of_the_page_and_the_notifications(
        self, service: CaseScreenshotsService, db: Session, owner: User, folders_photographed: list[str]
    ) -> None:
        notification: Notification = Notification(
            user_id=owner.id,
            category=_MODULE_KEY,
            level="warning",
            title="Entreprise Test",
            body="Site piraté",
            url="/dashboard/fake/sites/7",
            attachments={
                _CASE_KEY: {
                    "status": "ready",
                    "version": 2,
                    "website_url": _WEBSITE,
                    "started_at": (naive_utc_now() - timedelta(days=3)).isoformat(),
                    "items": [{"view": "problem", "label": "Le problème", "url": "https://bucket.example/old.webp"}],
                }
            },
        )
        db.add(notification)
        db.commit()
        from_the_notification: NotificationProblemPhotograph | None = (
            NotificationDetailService().latest_problem_photograph(
                db, user_id=owner.id, module_key=_MODULE_KEY, case_key=_CASE_KEY
            )
        )
        _page(service, db, owner, _PROBLEM)
        from_the_page: NotificationProblemPhotograph | None = NotificationDetailService().latest_problem_photograph(
            db, user_id=owner.id, module_key=_MODULE_KEY, case_key=_CASE_KEY
        )

        of_another_problem: NotificationProblemPhotograph | None = (
            NotificationDetailService().latest_problem_photograph(
                db,
                user_id=owner.id,
                module_key=_MODULE_KEY,
                case_key=_CASE_KEY,
                problem_view=NotificationProblemView(label="Les articles publiés sur le site"),
            )
        )

        assert from_the_notification is not None and from_the_notification.url == "https://bucket.example/old.webp"
        assert from_the_page is not None and from_the_page.url.endswith(f"{_CASE_KEY}-problem.webp")
        assert of_another_problem is None

    def test_the_photographs_of_a_page_not_opened_for_ninety_days_are_deleted_with_their_files(
        self,
        service: CaseScreenshotsService,
        db: Session,
        owner: User,
        folders_photographed: list[str],
        deleted_files: list[str],
    ) -> None:
        _page(service, db, owner)
        row: ModuleCaseScreenshots = db.query(ModuleCaseScreenshots).one()
        row.updated_at = naive_utc_now() - timedelta(days=91)
        db.commit()

        service.purge_unopened_pages()

        db.expire_all()
        assert db.query(ModuleCaseScreenshots).count() == 0
        assert deleted_files == [f"images/cases/{_MODULE_KEY}/{owner.id}/1/{_CASE_KEY}-desktop.webp"]
