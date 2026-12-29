"""Shared panel and fitted PNG geometry. All rectangles are right/bottom exclusive."""

from __future__ import annotations

from math import ceil, floor
from typing import NamedTuple

from vlp.lessons.lesson import LessonError
from vlp.render.text import Font, FontBook, fit
from vlp.render.theme import Theme


class Rect(NamedTuple):
    x: int
    y: int
    width: int
    height: int

    @property
    def size(self) -> tuple[int, int]:
        return self.width, self.height


class Placement(NamedTuple):
    panel: Rect
    image: Rect


def _fit(size: tuple[int, int], w: int, h: int) -> tuple[int, int]:
    """Match Pillow thumbnail's aspect-error rounding, including half-pixel ties."""
    iw, ih = size
    if iw <= w and ih <= h:
        return size
    aspect = iw / ih
    if w / h >= aspect:
        ideal = h * aspect
        return max(1, min(floor(ideal), ceil(ideal), key=lambda n: abs(aspect - n / h))), h
    ideal = w / aspect
    return w, max(1, min(floor(ideal), ceil(ideal), key=lambda n: abs(aspect - w / n) if n else 0))


CAPTION_HEIGHT = 80
FOOTER_SPACE = 105


def figure_layout(
    kind: str, layout: str, canvas: tuple[int, int], theme: Theme, image_size: tuple[int, int], *, caption: bool = False
) -> Placement:
    width, height = canvas
    if layout == "evidence" and kind == "mcq":
        panel = Rect(theme.X0, 300, round((theme.X1 - theme.X0) * 0.45) - 18, 460)
    elif layout == "evidence-wide" and kind == "mcq":
        # Internal answer-phase geometry: question above, answer and rationale below.
        panel = Rect(theme.X0, 470, theme.X1 - theme.X0, 288)
    elif layout == "left" and kind in ("text", "steps", "mcq", "practice"):
        panel = Rect(theme.X0, 245, round((theme.X1 - theme.X0) * 0.45) - 18, height - 95 - 245)
    elif layout == "full" and kind == "text":
        top = 275
        panel = Rect(theme.X0, top, theme.X1 - theme.X0, height - FOOTER_SPACE - top - (CAPTION_HEIGHT if caption else 0))
    else:
        raise LessonError(f"unsupported figure_layout {layout} on {kind}")
    if min(panel.size) <= 32 or panel.x + panel.width > width or min(image_size) <= 0:
        raise LessonError("canvas or image too small for figure")
    w, h = _fit(image_size, panel.width - 32, panel.height - 32)
    return Placement(panel, Rect(panel.x + (panel.width - w) // 2, panel.y + (panel.height - h) // 2, w, h))


def fit_caption(book: FontBook, width: float, text: str) -> tuple[Font, list[str], float]:
    return fit(book, text, width - 40, CAPTION_HEIGHT - 16, 44, max_lines=1, where="figure caption")
