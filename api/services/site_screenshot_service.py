"""
Photographs a public website, on a computer and on a phone, for a notification's detail page or a product module's
own page of a case, and the pages a module builds to show a case's problem: on its own, or framed inside the site's
page.

Google PageSpeed Insights loads the page in its own browser and hands back the whole page as an image: nothing runs
a browser on the server, whose memory is shared with other projects. The top of each page (what a visitor sees
first) is kept, plus the whole page on a computer, as WebP files in the bucket; a page with its problem framed is cut
around the frame instead. The pages a module builds are put in the bucket only while they are photographed.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import io
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from typing import Any, ClassVar

import httpx
from PIL import Image, ImageChops

from core.config import settings
from services.problem_frame import ProblemFrame
from services.r2_storage_service import r2_storage

logger = logging.getLogger(__name__)


class SiteScreenshotError(Exception):
    """The site could not be photographed; the message says why, in French."""


@dataclass(frozen=True)
class SiteScreenshot:
    """
    One photograph of a site.

    Attributes:
        view: ``problem``, ``desktop`` or ``mobile``.
        url: The top of the page, as a visitor sees it first.
        full_url: The whole page, None when only the top is kept.
        key: The bucket key of the top, to purge it with its notification.
        full_key: The bucket key of the whole page, None when it is not kept.
    """

    view: str
    url: str
    full_url: str | None
    key: str
    full_key: str | None


@dataclass(frozen=True)
class ScreenshotFolder:
    """
    Where the photographs of a case are filed in the bucket.

    Attributes:
        path: The folder: a notification's, or a product module's page of its cases.
        case_key: The case the photographs show.
    """

    path: str
    case_key: str


@dataclass(frozen=True)
class _ScreenView:
    """How one view is asked of PageSpeed Insights and cut."""

    view: str
    strategy: str
    visible_height: int
    keeps_full_page: bool
    is_cut_to_its_content: bool = False
    is_cut_around_the_problem_frame: bool = False


class SiteScreenshotService:
    """Asks PageSpeed Insights for the pages, cuts them and stores them."""

    PAGESPEED_URL: ClassVar[str] = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
    REQUEST_TIMEOUT_SECONDS: ClassVar[float] = 150.0
    FULL_PAGE_MAXIMUM_HEIGHT: ClassVar[int] = 6000
    WEBP_QUALITY: ClassVar[int] = 80
    VIEWS: ClassVar[tuple[_ScreenView, ...]] = (
        _ScreenView(view="desktop", strategy="desktop", visible_height=860, keeps_full_page=True),
        _ScreenView(view="mobile", strategy="mobile", visible_height=840, keeps_full_page=False),
    )
    PROBLEM_VIEW: ClassVar[_ScreenView] = _ScreenView(
        view="problem", strategy="desktop", visible_height=900, keeps_full_page=True, is_cut_to_its_content=True
    )
    BLANK_TOLERANCE: ClassVar[int] = 32
    BLANK_MARGIN: ClassVar[int] = 24
    _FAILURE_SENTENCES_BY_LIGHTHOUSE_ERROR: ClassVar[dict[str, str]] = {
        "INSECURE_DOCUMENT_REQUEST": (
            "Le navigateur refuse d’ouvrir la page : son certificat de sécurité n’est pas valable."
        ),
        "CHROME_INTERSTITIAL_ERROR": "Le navigateur affiche un avertissement à la place de la page.",
        "ERRORED_DOCUMENT_REQUEST": "Le site répond par une erreur au lieu de la page.",
        "FAILED_DOCUMENT_REQUEST": "Le site ne répond pas.",
        "DNS_FAILURE": "L’adresse du site ne mène plus nulle part.",
        "NO_FCP": "La page reste blanche pendant le chargement.",
        "PAGE_HUNG": "La page ne finit pas de se charger.",
    }
    _LIGHTHOUSE_ERROR_CODE: ClassVar[re.Pattern[str]] = re.compile(r"Lighthouse returned error: ([A-Z_]+)")

    async def capture(
        self, website_url: str, *, folder: ScreenshotFolder, framed_page_html: str | None = None
    ) -> list[SiteScreenshot]:
        """
        Photograph a site on a computer and on a phone.

        Args:
            website_url: The public address of the site.
            folder: Where the photographs are filed.
            framed_page_html: The site's page its module rebuilt with the problem in view, the element of the problem
                marked (:class:`ProblemFrame`): each view is then this page cut around the frame, and the site as it
                looks only where the frame does not show.

        Returns:
            The photographs that could be taken, the computer first.

        Raises:
            SiteScreenshotError: Neither view could be taken, or the bucket is not configured.
        """
        if not r2_storage.is_configured():
            raise SiteScreenshotError("Le stockage des captures n’est pas configuré.")
        if framed_page_html is None:
            return await self._capture_views(website_url, None, folder)
        async with self._hosted(ProblemFrame.drawn_on(framed_page_html), folder) as framed_page_url:
            return await self._capture_views(website_url, framed_page_url, folder)

    async def capture_page(self, page_html: str, *, folder: ScreenshotFolder) -> SiteScreenshot:
        """
        Photograph a page the core hosts only for the photograph: the page of a case's problem, brought into view.

        Args:
            page_html: The page.
            folder: Where the photograph is filed.

        Returns:
            The photograph, on a computer.

        Raises:
            SiteScreenshotError: The page could not be photographed, or the bucket is not configured.
        """
        if not r2_storage.is_configured():
            raise SiteScreenshotError("Le stockage des captures n’est pas configuré.")
        async with (
            self._hosted(page_html, folder) as page_url,
            httpx.AsyncClient(timeout=self.REQUEST_TIMEOUT_SECONDS) as client,
        ):
            return await self._capture_view(client, page_url, self.PROBLEM_VIEW, folder)

    @asynccontextmanager
    async def _hosted(self, page_html: str, folder: ScreenshotFolder) -> AsyncIterator[str]:
        """A page put in the bucket for as long as it is photographed; yields its public address."""
        page_key: str = r2_storage.problem_page_key(folder.path, folder.case_key)
        page_url: str = await asyncio.to_thread(
            r2_storage.upload_bytes, page_key, page_html.encode("utf-8"), "text/html; charset=utf-8"
        )
        try:
            yield page_url
        finally:
            await asyncio.to_thread(r2_storage.delete, page_key)

    async def _capture_views(
        self, website_url: str, framed_page_url: str | None, folder: ScreenshotFolder
    ) -> list[SiteScreenshot]:
        """
        The views of a site that could be taken.

        Raises:
            SiteScreenshotError: None could be taken.
        """
        async with httpx.AsyncClient(timeout=self.REQUEST_TIMEOUT_SECONDS) as client:
            outcomes: list[SiteScreenshot | BaseException] = await asyncio.gather(
                *(self._capture_site_view(client, website_url, framed_page_url, view, folder) for view in self.VIEWS),
                return_exceptions=True,
            )
        screenshots: list[SiteScreenshot] = [outcome for outcome in outcomes if isinstance(outcome, SiteScreenshot)]
        if screenshots:
            return screenshots
        first_failure: BaseException | SiteScreenshot = outcomes[0]
        if isinstance(first_failure, SiteScreenshotError):
            raise first_failure
        logger.warning("[SiteScreenshot] %s could not be photographed: %r", website_url, first_failure)
        raise SiteScreenshotError("La page n’a pas pu être photographiée.")

    async def _capture_site_view(
        self,
        client: httpx.AsyncClient,
        website_url: str,
        framed_page_url: str | None,
        view: _ScreenView,
        folder: ScreenshotFolder,
    ) -> SiteScreenshot:
        """One view of a site: its framed page cut around the frame when the frame shows there, else as it looks."""
        if framed_page_url is not None:
            try:
                return await self._capture_view(
                    client, framed_page_url, replace(view, is_cut_around_the_problem_frame=True), folder
                )
            except SiteScreenshotError as error:
                logger.info(
                    "[SiteScreenshot] the framed %s view of %s was not taken: %s", view.view, website_url, error
                )
        return await self._capture_view(client, website_url, view, folder)

    async def _capture_view(
        self, client: httpx.AsyncClient, website_url: str, view: _ScreenView, folder: ScreenshotFolder
    ) -> SiteScreenshot:
        """One view of a site, asked, cut and stored."""
        page_image: bytes = await self._full_page_image(client, website_url, view.strategy)
        visible, full = await asyncio.to_thread(self._cut, page_image, view)
        key: str = r2_storage.screenshot_key(folder.path, folder.case_key, view.view)
        url: str = await asyncio.to_thread(r2_storage.upload_bytes, key, visible, "image/webp")
        full_key: str | None = None
        full_url: str | None = None
        if full is not None:
            full_key = r2_storage.screenshot_key(folder.path, folder.case_key, f"{view.view}-full")
            full_url = await asyncio.to_thread(r2_storage.upload_bytes, full_key, full, "image/webp")
        return SiteScreenshot(view=view.view, url=url, full_url=full_url, key=key, full_key=full_key)

    async def _full_page_image(self, client: httpx.AsyncClient, website_url: str, strategy: str) -> bytes:
        """
        The whole page as PageSpeed Insights photographed it.

        Raises:
            SiteScreenshotError: PageSpeed Insights could not load the page, or answered without a photograph.
        """
        params: list[tuple[str, str]] = [("url", website_url), ("strategy", strategy), ("category", "PERFORMANCE")]
        if settings.pagespeed_api_key:
            params.append(("key", settings.pagespeed_api_key))
        try:
            response: httpx.Response = await client.get(self.PAGESPEED_URL, params=params)
        except httpx.HTTPError as error:
            raise SiteScreenshotError("Le service de capture de Google ne répond pas.") from error
        if response.status_code == 429:
            raise SiteScreenshotError("Trop de captures demandées en même temps : réessayez dans un moment.")
        if response.status_code != 200:
            raise SiteScreenshotError(self._failure_of(response))
        payload: dict[str, Any] = response.json()
        lighthouse: dict[str, Any] = payload.get("lighthouseResult") or {}
        runtime_error: dict[str, Any] = lighthouse.get("runtimeError") or {}
        if runtime_error.get("code") and runtime_error.get("code") != "NO_ERROR":
            raise SiteScreenshotError(
                self._FAILURE_SENTENCES_BY_LIGHTHOUSE_ERROR.get(
                    str(runtime_error["code"]), "La page n’a pas pu être photographiée."
                )
            )
        data_uri: object = ((lighthouse.get("fullPageScreenshot") or {}).get("screenshot") or {}).get("data")
        if not isinstance(data_uri, str) or "," not in data_uri:
            raise SiteScreenshotError("Google n’a pas rendu de capture de la page.")
        try:
            return base64.b64decode(data_uri.split(",", 1)[1])
        except (binascii.Error, ValueError) as error:
            raise SiteScreenshotError("Google n’a pas rendu de capture de la page.") from error

    def _failure_of(self, response: httpx.Response) -> str:
        """Why PageSpeed Insights refused, from the Lighthouse error its message names."""
        try:
            message: str = str(((response.json() or {}).get("error") or {}).get("message") or "")
        except ValueError:
            message = ""
        code: re.Match[str] | None = self._LIGHTHOUSE_ERROR_CODE.search(message)
        if code is not None and code.group(1) in self._FAILURE_SENTENCES_BY_LIGHTHOUSE_ERROR:
            return self._FAILURE_SENTENCES_BY_LIGHTHOUSE_ERROR[code.group(1)]
        logger.info("[SiteScreenshot] PageSpeed answered %s: %s", response.status_code, message[:300])
        return "La page n’a pas pu être photographiée."

    def _cut(self, page_image: bytes, view: _ScreenView) -> tuple[bytes, bytes | None]:
        """
        The top of the page, or the part around its problem's frame, and, when the view keeps it, the whole page (as
        much of it as is kept, down to the part shown), both as WebP.

        Raises:
            SiteScreenshotError: The photograph is not an image, or does not show the frame it is cut around.
        """
        try:
            with Image.open(io.BytesIO(page_image)) as image:
                page: Image.Image = image.convert("RGB")
        except (OSError, ValueError) as error:
            raise SiteScreenshotError("Google n’a pas rendu de capture lisible.") from error
        if view.is_cut_to_its_content:
            page = self._without_blank_edges(page)
        width, height = page.size
        top: int = 0
        if view.is_cut_around_the_problem_frame:
            frame_box: tuple[int, int, int, int] | None = ProblemFrame.box_in(page)
            if frame_box is None:
                raise SiteScreenshotError("Le problème n’apparaît pas sur la page photographiée.")
            top = ProblemFrame.visible_top(frame_box, height, view.visible_height)
        visible: bytes = self._webp(page.crop((0, top, width, min(height, top + view.visible_height))))
        if not view.keeps_full_page or height <= view.visible_height:
            return visible, None
        full_top: int = max(0, top + view.visible_height - self.FULL_PAGE_MAXIMUM_HEIGHT)
        return visible, self._webp(
            page.crop((0, full_top, width, min(height, full_top + self.FULL_PAGE_MAXIMUM_HEIGHT)))
        )

    def _without_blank_edges(self, page: Image.Image) -> Image.Image:
        """A page cut around what it shows, a margin kept: a short page is photographed on a tall white canvas."""
        background: Image.Image = Image.new("RGB", page.size, page.getpixel((0, 0)))
        marks: Image.Image = (
            ImageChops.difference(page, background)
            .convert("L")
            .point(lambda level: 255 if level > self.BLANK_TOLERANCE else 0)
        )
        content_box: tuple[int, int, int, int] | None = marks.getbbox()
        if content_box is None:
            return page
        left, top, right, bottom = content_box
        return page.crop(
            (
                max(left - self.BLANK_MARGIN, 0),
                max(top - self.BLANK_MARGIN, 0),
                min(right + self.BLANK_MARGIN, page.width),
                min(bottom + self.BLANK_MARGIN, page.height),
            )
        )

    def _webp(self, image: Image.Image) -> bytes:
        """An image encoded as WebP."""
        buffer: io.BytesIO = io.BytesIO()
        image.save(buffer, format="WEBP", quality=self.WEBP_QUALITY, method=4)
        return buffer.getvalue()


site_screenshot_service = SiteScreenshotService()
