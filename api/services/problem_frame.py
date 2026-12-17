"""
The red frame around a case's problem shown in its site's own page: drawn on the page before it is photographed, then
found again on the photograph, which is cut around it.

The module marks the element that holds the problem with ``data-problem-frame``, its value the caption to show, and
puts it before anything the site shows. The frame is a red border with that caption on a black band right under its
top edge, and the photograph is cut around the first one from its top: a red box of the site's own drawn the same way
further down is not taken for it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import ClassVar

from PIL import Image, ImageChops, ImageFilter


@dataclass(frozen=True)
class _RedEdge:
    """Rows of a photograph crossed by one long red line: the top or the bottom border of a frame."""

    top: int
    bottom: int
    left: int
    right: int


class ProblemFrame:
    """Draws the frame around the problem of a site's page, and finds it on the page's photograph."""

    _STYLE: ClassVar[str] = (
        "[data-problem-frame]{border:6px solid #dc2626!important;box-sizing:border-box!important;"
        "min-width:min(280px,100%)!important;margin:24px 0!important;padding:0 16px 16px!important;"
        "background:#fff!important;outline:none!important}"
        "[data-problem-frame]::before{content:attr(data-problem-frame);display:block!important;"
        "margin:0 -16px 16px!important;padding:6px 12px!important;background:#111!important;color:#fff!important;"
        "font:700 15px/1.4 Arial,Helvetica,sans-serif!important;text-align:left!important}"
    )
    _HEAD_CLOSING_TAG: ClassVar[re.Pattern[str]] = re.compile(r"</head\s*>", re.IGNORECASE)
    _RED_RANGES: ClassVar[tuple[tuple[int, int], ...]] = ((180, 245), (12, 90), (12, 90))
    _BLACK_RANGES: ClassVar[tuple[tuple[int, int], ...]] = ((0, 70), (0, 70), (0, 70))
    _RED_RUN: ClassVar[re.Pattern[bytes]] = re.compile(rb"\xff+")
    _SHORTEST_EDGE: ClassVar[int] = 120
    _EDGE_TOLERANCE: ClassVar[int] = 8
    _SIDE_SEARCH_WIDTH: ClassVar[int] = 16
    _SIDE_SHARE: ClassVar[float] = 0.85
    _CAPTION_ROWS_LOOKED_AT: ClassVar[int] = 20
    _CAPTION_ROWS_NEEDED: ClassVar[int] = 8
    _CAPTION_SHARE: ClassVar[float] = 0.8
    _MARGIN: ClassVar[int] = 24

    @classmethod
    def drawn_on(cls, page_html: str) -> str:
        """
        A page with the frame drawn around the element its module marked.

        Args:
            page_html: The page the module built.

        Returns:
            The same page, the frame's style added at the end of its head, or at its end when it has no head.
        """
        style: str = f"<style>{cls._STYLE}</style>"
        head_closing_tag: re.Match[str] | None = cls._HEAD_CLOSING_TAG.search(page_html)
        if head_closing_tag is None:
            return page_html + style
        return page_html[: head_closing_tag.start()] + style + page_html[head_closing_tag.start() :]

    @classmethod
    def box_in(cls, page: Image.Image) -> tuple[int, int, int, int] | None:
        """
        Where the frame is on the photograph of a page.

        Args:
            page: The whole page, photographed (RGB).

        Returns:
            The frame's box (left, top, right, bottom), None when the photograph does not show it.
        """
        red: Image.Image = cls._pixels_within(page, cls._RED_RANGES).filter(ImageFilter.MaxFilter(3))
        black: Image.Image = cls._pixels_within(page, cls._BLACK_RANGES)
        edges: list[_RedEdge] = cls._red_edges(red)
        for index, top_edge in enumerate(edges):
            for bottom_edge in edges[index + 1 :]:
                if cls._is_frame(red, black, top_edge, bottom_edge):
                    return top_edge.left, top_edge.top, top_edge.right, bottom_edge.bottom
        return None

    @classmethod
    def visible_top(cls, box: tuple[int, int, int, int], page_height: int, visible_height: int) -> int:
        """
        Where to start the top of a photograph cut around the frame.

        Args:
            box: The frame's box.
            page_height: The height of the whole page.
            visible_height: The height of the photograph.

        Returns:
            The row the frame is centred from when it fits, else the row just above it; within the page.
        """
        frame_top: int = box[1]
        frame_height: int = box[3] - box[1]
        if frame_height + 2 * cls._MARGIN <= visible_height:
            window_top: int = frame_top - (visible_height - frame_height) // 2
        else:
            window_top = frame_top - cls._MARGIN
        return max(0, min(window_top, page_height - visible_height))

    @staticmethod
    def _pixels_within(page: Image.Image, ranges: tuple[tuple[int, int], ...]) -> Image.Image:
        """The pixels whose red, green and blue levels all fall within their ranges, white on black."""
        masks: list[Image.Image] = [
            channel.point(lambda level, low=low, high=high: 255 if low <= level <= high else 0)
            for channel, (low, high) in zip(page.split(), ranges, strict=True)
        ]
        return ImageChops.multiply(ImageChops.multiply(masks[0], masks[1]), masks[2])

    @classmethod
    def _red_edges(cls, red: Image.Image) -> list[_RedEdge]:
        """The bands of rows crossed by one long red line, from the top of the page."""
        width, height = red.size
        row_levels: bytes = red.resize((1, height), Image.Resampling.BOX).tobytes()
        edges: list[_RedEdge] = []
        for row, level in enumerate(row_levels):
            if level * width / 255 < cls._SHORTEST_EDGE:
                continue
            runs: list[tuple[int, int]] = [
                run.span() for run in cls._RED_RUN.finditer(red.crop((0, row, width, row + 1)).tobytes())
            ]
            left, right = max(runs, key=lambda run: run[1] - run[0])
            if right - left < cls._SHORTEST_EDGE:
                continue
            last: _RedEdge | None = edges[-1] if edges else None
            if last is not None and last.bottom == row - 1 and cls._have_same_ends(last, left, right):
                edges[-1] = _RedEdge(top=last.top, bottom=row, left=min(last.left, left), right=max(last.right, right))
            else:
                edges.append(_RedEdge(top=row, bottom=row, left=left, right=right))
        return edges

    @classmethod
    def _have_same_ends(cls, edge: _RedEdge, left: int, right: int) -> bool:
        """Whether a red line starts and ends where an edge does."""
        return abs(edge.left - left) <= cls._EDGE_TOLERANCE and abs(edge.right - right) <= cls._EDGE_TOLERANCE

    @classmethod
    def _is_frame(cls, red: Image.Image, black: Image.Image, top_edge: _RedEdge, bottom_edge: _RedEdge) -> bool:
        """Whether two red edges close a frame: red sides between them, the black caption band under the top one."""
        if not cls._have_same_ends(top_edge, bottom_edge.left, bottom_edge.right):
            return False
        inside_top: int = top_edge.bottom + 1
        inside_bottom: int = bottom_edge.top
        if inside_bottom - inside_top < cls._CAPTION_ROWS_LOOKED_AT:
            return False
        left_side: float = cls._reddest_column_share(
            red,
            top_edge.left - cls._SIDE_SEARCH_WIDTH // 4,
            top_edge.left + cls._SIDE_SEARCH_WIDTH,
            inside_top,
            inside_bottom,
        )
        right_side: float = cls._reddest_column_share(
            red,
            top_edge.right - cls._SIDE_SEARCH_WIDTH,
            top_edge.right + cls._SIDE_SEARCH_WIDTH // 4,
            inside_top,
            inside_bottom,
        )
        return (
            left_side >= cls._SIDE_SHARE
            and right_side >= cls._SIDE_SHARE
            and cls._has_caption_band(black, top_edge, inside_top)
        )

    @staticmethod
    def _reddest_column_share(red: Image.Image, left: int, right: int, top: int, bottom: int) -> float:
        """The share of red rows in the reddest column of a strip."""
        left, right = max(left, 0), min(right, red.width)
        if right <= left:
            return 0.0
        column_levels: bytes = (
            red.crop((left, top, right, bottom)).resize((right - left, 1), Image.Resampling.BOX).tobytes()
        )
        return max(column_levels) / 255

    @classmethod
    def _has_caption_band(cls, black: Image.Image, top_edge: _RedEdge, inside_top: int) -> bool:
        """Whether the rows under a frame's top edge hold the black band of its caption, from one side to the other."""
        left: int = top_edge.left + cls._SIDE_SEARCH_WIDTH
        right: int = top_edge.right - cls._SIDE_SEARCH_WIDTH
        rows: bytes = (
            black.crop((left, inside_top, right, inside_top + cls._CAPTION_ROWS_LOOKED_AT))
            .resize((1, cls._CAPTION_ROWS_LOOKED_AT), Image.Resampling.BOX)
            .tobytes()
        )
        black_rows: int = sum(1 for level in rows if level >= cls._CAPTION_SHARE * 255)
        return black_rows >= cls._CAPTION_ROWS_NEEDED
