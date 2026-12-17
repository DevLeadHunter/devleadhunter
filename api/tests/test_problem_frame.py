"""The red frame around a problem shown in its site's own page, found again on the page's photograph."""

from __future__ import annotations

import asyncio
import io
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

import pytest
from PIL import Image, ImageDraw

from services.problem_frame import ProblemFrame
from services.r2_storage_service import r2_storage
from services.site_screenshot_service import (
    ScreenshotFolder,
    SiteScreenshot,
    SiteScreenshotError,
    SiteScreenshotService,
)

_FRAME_RED: str = "#dc2626"
_CAPTION_BLACK: str = "#111111"


def _photographed(
    width: int,
    height: int,
    *,
    frames: Sequence[tuple[int, int, int, int]] = (),
    red_boxes: Sequence[tuple[int, int, int, int]] = (),
    red_bars: Sequence[tuple[int, int, int, int]] = (),
) -> Image.Image:
    """A page as PageSpeed hands it back (JPEG): white, with the frames, red boxes and red bars drawn on it."""
    page: Image.Image = Image.new("RGB", (width, height), "white")
    drawing: ImageDraw.ImageDraw = ImageDraw.Draw(page)
    for left, top, right, bottom in frames:
        drawing.rectangle((left, top, right, bottom), outline=_FRAME_RED, width=6)
        drawing.rectangle((left + 6, top + 6, right - 6, top + 38), fill=_CAPTION_BLACK)
        drawing.text((left + 18, top + 14), "Caché aux visiteurs, rendu visible ici", fill="white")
        drawing.text((left + 18, top + 60), "Casino en ligne → casino-exemple.test", fill="#b91c1c")
    for box in red_boxes:
        drawing.rectangle(box, outline=_FRAME_RED, width=6)
    for box in red_bars:
        drawing.rectangle(box, fill=_FRAME_RED)
    compressed: io.BytesIO = io.BytesIO()
    page.save(compressed, format="JPEG", quality=70)
    with Image.open(io.BytesIO(compressed.getvalue())) as image:
        return image.convert("RGB")


@pytest.mark.parametrize(
    ("page", "expected_box"),
    [
        pytest.param(
            _photographed(1350, 3000, frames=[(100, 2000, 900, 2300)]), (100, 2000, 900, 2300), id="on a computer"
        ),
        pytest.param(_photographed(412, 5000, frames=[(30, 4200, 382, 4900)]), (30, 4200, 382, 4900), id="on a phone"),
        pytest.param(
            _photographed(1350, 3000, frames=[(60, 1500, 700, 1800)], red_bars=[(0, 0, 1349, 120)]),
            (60, 1500, 700, 1800),
            id="under a red header",
        ),
        pytest.param(
            _photographed(1350, 3000, frames=[(60, 1500, 700, 1800)], red_boxes=[(100, 400, 900, 700)]),
            (60, 1500, 700, 1800),
            id="under a red box of the site's own",
        ),
        pytest.param(
            _photographed(1350, 3000, red_boxes=[(100, 400, 900, 700)]), None, id="a red box of the site's own alone"
        ),
        pytest.param(
            _photographed(1350, 3000, red_bars=[(0, 0, 1349, 120), (0, 2800, 1349, 2999)]), None, id="two red bars"
        ),
        pytest.param(_photographed(1350, 3000), None, id="nothing red"),
    ],
)
def test_the_frame_is_found_on_the_photograph_and_nothing_else_is_taken_for_it(
    page: Image.Image, expected_box: tuple[int, int, int, int] | None
) -> None:
    found_box: tuple[int, int, int, int] | None = ProblemFrame.box_in(page)

    if expected_box is None:
        assert found_box is None
    else:
        assert found_box is not None
        assert all(abs(found - expected) <= 2 for found, expected in zip(found_box, expected_box, strict=True))


@pytest.mark.parametrize(
    ("box", "page_height", "expected_top"),
    [
        pytest.param((100, 2000, 900, 2300), 3000, 1720, id="centred"),
        pytest.param((100, 100, 900, 300), 3000, 0, id="near the top of the page"),
        pytest.param((100, 2700, 900, 2950), 3000, 2140, id="near the bottom of the page"),
        pytest.param((100, 1000, 900, 2500), 3000, 976, id="taller than the photograph"),
        pytest.param((100, 100, 900, 300), 500, 0, id="on a page shorter than the photograph"),
    ],
)
def test_the_photograph_cut_around_the_frame_starts_where_it_shows_the_whole_frame_in_the_page(
    box: tuple[int, int, int, int], page_height: int, expected_top: int
) -> None:
    assert ProblemFrame.visible_top(box, page_height, 860) == expected_top


def test_the_frame_s_style_is_drawn_at_the_end_of_the_head_or_at_the_end_of_a_page_without_one() -> None:
    with_head: str = ProblemFrame.drawn_on(
        "<!doctype html><html><head><title>Accueil</title></head><body></body></html>"
    )
    without_head: str = ProblemFrame.drawn_on("<p>Accueil</p>")

    assert with_head.startswith("<!doctype html><html><head><title>Accueil</title><style>[data-problem-frame]{")
    assert with_head.endswith("</style></head><body></body></html>")
    assert without_head.startswith("<p>Accueil</p><style>[data-problem-frame]{")


def _png(page: Image.Image) -> bytes:
    """A photograph as the bytes PageSpeed hands back."""
    buffer: io.BytesIO = io.BytesIO()
    page.save(buffer, format="PNG")
    return buffer.getvalue()


def test_a_framed_page_is_cut_around_its_frame_and_its_whole_page_keeps_the_frame() -> None:
    page: Image.Image = _photographed(1350, 8000, frames=[(100, 7400, 900, 7700)])
    service: SiteScreenshotService = SiteScreenshotService()

    top, whole = service._cut(_png(page), replace(SiteScreenshotService.VIEWS[0], is_cut_around_the_problem_frame=True))  # pyright: ignore[reportPrivateUsage]

    with Image.open(io.BytesIO(top)) as top_image:
        assert top_image.size == (1350, 860)
        assert ProblemFrame.box_in(top_image.convert("RGB")) is not None
    assert whole is not None
    with Image.open(io.BytesIO(whole)) as whole_image:
        assert whole_image.size == (1350, 6000)
        assert ProblemFrame.box_in(whole_image.convert("RGB")) is not None


def test_a_framed_page_whose_frame_does_not_show_gives_no_photograph() -> None:
    service: SiteScreenshotService = SiteScreenshotService()

    with pytest.raises(SiteScreenshotError, match="Le problème n’apparaît pas"):
        service._cut(
            _png(_photographed(412, 3000)),
            replace(SiteScreenshotService.VIEWS[1], is_cut_around_the_problem_frame=True),
        )  # pyright: ignore[reportPrivateUsage]


def test_a_view_where_the_frame_does_not_show_photographs_the_site_as_it_looks(monkeypatch: pytest.MonkeyPatch) -> None:
    pages_asked: list[tuple[str, str]] = []
    deleted: list[str] = []
    framed_on_a_computer: bytes = _png(_photographed(1350, 3000, frames=[(100, 2000, 900, 2300)]))
    without_a_frame: bytes = _png(_photographed(412, 3000))

    def upload_bytes(key: str, data: bytes, content_type: str | None = None) -> str:
        return f"https://r2.test/{key}"

    async def full_page_image(_self: SiteScreenshotService, _client: Any, page_url: str, strategy: str) -> bytes:
        is_framed_page: bool = page_url.startswith("https://r2.test/")
        pages_asked.append(("framed page" if is_framed_page else page_url, strategy))
        return framed_on_a_computer if is_framed_page and strategy == "desktop" else without_a_frame

    monkeypatch.setattr(r2_storage, "is_configured", lambda: True)
    monkeypatch.setattr(r2_storage, "upload_bytes", upload_bytes)
    monkeypatch.setattr(r2_storage, "delete", deleted.append)
    monkeypatch.setattr(SiteScreenshotService, "_full_page_image", full_page_image)

    screenshots: list[SiteScreenshot] = asyncio.run(
        SiteScreenshotService().capture(
            "https://www.jardins-guillot.test/",
            folder=ScreenshotFolder(path="images/cases/site-care/1", case_key="site-7"),
            framed_page_html='<div data-problem-frame="Caché aux visiteurs">casino</div>',
        )
    )

    assert [screenshot.view for screenshot in screenshots] == ["desktop", "mobile"]
    assert sorted(pages_asked) == [
        ("framed page", "desktop"),
        ("framed page", "mobile"),
        ("https://www.jardins-guillot.test/", "mobile"),
    ]
    assert len(deleted) == 1
