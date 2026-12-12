"""Visual themes. A theme supplies the background, colours and drawing primitives.

* whiteboard: off-white board, Kalam handwriting, marker colours, hand-drawn (wobbly) lines,
  underlines, circles and arrows (ported from the working MSCE pipeline).
* cards: clean flat cards with Noto Sans Devanagari and straight shapes.
* chai_hybrid (default): ChaiCode Dark for concept/title/summary slides and ChaiCode Warm Light for worked
  examples, quizzes and step-by-step slides (see vlp.render.chai). chai_dark / chai_light use one mode only.
* masterji, amber_glow, editorial_cream, classroom, neon_blue, chalkboard, glass_purple: extra looks built on the
  ChaiCode machinery (see vlp.render.looks).

Which theme a video uses: `vlp render --theme` > the episode JSON "theme" > the series / style `theme:` >
DEFAULT_THEME (`resolve_theme`).

A theme may be a "mode switcher": `for_kind(kind, slide)` returns the theme to draw that slide with (the
legacy themes return themselves), so layouts and the compositor never need to know about modes.
"""

from __future__ import annotations

import difflib
import math
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from vlp.config import DEFAULT_THEME, ConfigError
from vlp.render.text import FontBook

Colour = tuple[int, int, int]
HEADER_SEP = "   ·   "  # the compositor joins header primary/secondary with this


@dataclass(frozen=True)
class OptionStyle:
    """How one MCQ option box is drawn. v: 0 idle, 1 being read, 2 the answer, 3 a wrong option."""

    text: Any
    stroke: Any
    fill: Any = None
    width: int = 5
    check: Any = None  # colour of a separately drawn tick (None: a "✓" is appended to the text)
    strike: Any = None  # colour of a diagonal "eliminated" slash across the option (None: no slash)


class Theme:
    name = "base"
    board: Colour = (255, 255, 255)
    ink: Colour = (34, 36, 44)
    muted: Colour = (120, 126, 136)
    highlight: Any = (255, 236, 120)  # pill behind [[x]]; None = no pill
    highlight_ink: Any = None  # text colour inside the pill / for [[x]] when there is no pill
    smooth: bool = False  # anti-aliased pills in draw_markup
    markers: dict[str, Colour] = {}
    mode = "legacy"
    shows_progress = False  # draws a "03 / 08" counter + bar, so the picture depends on the slide's position
    underline_key = False  # headings with a [[key phrase]] underline only that phrase (no full-width rule)
    highlight_underline: Any = None  # colour of a bar drawn under every [[x]] (None: no bar)
    vibe = ""  # one line for `vlp themes`
    best_for = ""

    def __init__(self, book: FontBook, width: int, height: int):
        self.book = book
        self.W, self.H = width, height
        self.X0, self.X1 = int(width * 0.07), int(width * 0.93)

    def colour(self, name: str | None) -> Colour:
        return self.markers.get(name or "black", self.ink)

    @property
    def title_ink(self) -> Colour:
        return self.colour("blue")

    @property
    def subtitle_ink(self) -> Colour:
        return self.colour("green")

    @property
    def heading_ink(self) -> Colour:
        return self.ink

    def mark(self) -> dict[str, Any]:
        """Keyword arguments for draw_markup so [[x]] and {{x}} follow this theme."""
        out = {"highlight": self.highlight, "highlight_ink": self.highlight_ink, "accent": self.colour("red"),
               "smooth": self.smooth}
        if self.highlight_underline is not None:
            out["highlight_underline"] = self.highlight_underline
        return out

    def for_kind(self, kind: str | None, slide: dict[str, Any] | None = None) -> Theme:
        """The theme to draw a slide of this kind with (mode switchers override this)."""
        return self

    def option_style(self, v: int) -> OptionStyle:
        col = {0: self.ink, 1: self.colour("blue"), 2: self.colour("green"), 3: self.muted}[v]
        fill = {1: (232, 240, 255), 2: (222, 246, 230)}.get(v)
        return OptionStyle(text=col, stroke=col, fill=fill, width=7 if v in (1, 2) else 5)

    def timer_style(self) -> dict[str, Any]:
        return {"fill": (255, 255, 255), "outline": self.colour("orange"), "pie": (255, 225, 190),
                "text": self.colour("red")}

    # primitives (overridden)
    def line(self, d: ImageDraw.ImageDraw, p0: Any, p1: Any, col: Colour, w: int = 6, seed: int = 0) -> None:
        d.line([p0, p1], fill=col, width=w)

    def underline(self, d: ImageDraw.ImageDraw, x0: float, x1: float, y: float, col: Colour, w: int = 6,
                  seed: int = 1) -> None:
        d.line([(x0, y), (x1, y)], fill=col, width=w)

    def arrow(self, d: ImageDraw.ImageDraw, p0: Any, p1: Any, col: Colour, w: int = 7, seed: int = 3) -> None:
        self.line(d, p0, p1, col, w, seed)
        a = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
        for da in (0.45, -0.45):
            d.line([p1, (p1[0] - 26 * math.cos(a + da), p1[1] - 26 * math.sin(a + da))], fill=col, width=w)

    def ellipse(self, d: ImageDraw.ImageDraw, box: Any, col: Colour, w: int = 6, seed: int = 5) -> None:
        d.ellipse(box, outline=col, width=w)

    def box(self, d: ImageDraw.ImageDraw, box: Any, col: Colour, w: int = 6, seed: int = 9,
            fill: Colour | None = None) -> None:
        d.rounded_rectangle(box, radius=18, outline=col, width=w, fill=fill)

    def card(self, d: ImageDraw.ImageDraw, box: Any, col: Colour, seed: int = 9, tip: bool = False) -> None:
        """A framed block (flow step, tip, "next" box). Legacy themes draw the coloured hand-drawn box."""
        self.box(d, box, col, 5, seed)

    def background(self, header: str, kind_label: str, footer: str, logo: Path | None, *,
                   kind: str | None = None, progress: tuple[int, int] | None = None) -> Image.Image:
        raise NotImplementedError


class Whiteboard(Theme):
    name = "whiteboard"
    vibe = "Off-white marker board, hand-drawn wobbly lines"
    best_for = "Classic teacher-at-the-board lessons"
    board = (250, 249, 244)
    markers = {"black": (34, 36, 44), "blue": (28, 66, 190), "red": (206, 34, 46), "green": (16, 136, 72),
               "orange": (232, 118, 20), "purple": (122, 60, 186), "yellow": (206, 150, 0), "pink": (214, 52, 120)}

    def line(self, d, p0, p1, col, w=6, seed=0, wob=2.0):  # type: ignore[override]
        rnd = random.Random(seed)
        pts = []
        n = 14
        for i in range(n + 1):
            t = i / n
            x = p0[0] + (p1[0] - p0[0]) * t
            y = p0[1] + (p1[1] - p0[1]) * t
            if 0 < i < n:
                y += rnd.uniform(-wob, wob) + math.sin(t * math.pi * 2) * wob * .6
                x += rnd.uniform(-wob, wob) * .5
            pts.append((x, y))
        d.line(pts, fill=col, width=w, joint="curve")

    def underline(self, d, x0, x1, y, col, w=6, seed=1):
        self.line(d, (x0, y), (x1, y + 3), col, w, seed, 2.5)
        self.line(d, (x0 + 12, y + 12), (x1 - 20, y + 14), col, max(3, w - 2), seed + 7, 2.0)

    def ellipse(self, d, box, col, w=6, seed=5):
        rnd = random.Random(seed)
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        rx, ry = (box[2] - box[0]) / 2, (box[3] - box[1]) / 2
        pts = []
        steps = 60
        for i in range(int(steps * 1.08) + 1):
            a = -0.4 + i / steps * 2 * math.pi
            pts.append((cx + rx * math.cos(a) * (1 + rnd.uniform(-.012, .012)),
                        cy + ry * math.sin(a) * (1 + rnd.uniform(-.02, .02))))
        d.line(pts, fill=col, width=w, joint="curve")

    def box(self, d, box, col, w=6, seed=9, fill=None):
        x0, y0, x1, y1 = box
        if fill is not None:
            d.rectangle(box, fill=fill)
        self.line(d, (x0, y0), (x1, y0 - 2), col, w, seed)
        self.line(d, (x1, y0), (x1 + 2, y1), col, w, seed + 1)
        self.line(d, (x1, y1), (x0, y1 + 2), col, w, seed + 2)
        self.line(d, (x0, y1), (x0 - 2, y0), col, w, seed + 3)

    def background(self, header, kind_label, footer, logo, *, kind=None, progress=None):
        W, H = self.W, self.H
        im = Image.new("RGB", (W, H), self.board)
        d = ImageDraw.Draw(im)
        rnd = random.Random(2)
        for _ in range(900):
            x, y, g = rnd.randrange(W), rnd.randrange(H), rnd.randrange(-6, 5)
            d.point((x, y), fill=(self.board[0] + g, self.board[1] + g, self.board[2] + g))
        d.rectangle([0, 0, W - 1, H - 1], outline=(176, 182, 190), width=22)
        d.rectangle([22, 22, W - 23, H - 23], outline=(120, 126, 136), width=4)
        right = W - 60 - (110 if logo else 0)
        if kind_label:
            f = self.book.get(40)
            lw = f.length(kind_label) + 60
            self.box(d, (right - lw, 34, right, 106), self.colour("green"), 5, 4)
            f.draw(im, (right - lw / 2, 70), kind_label, self.colour("green"), "mm")
            right -= lw + 30
        f = self.book.get(50)
        size = 50
        while f.length(header) > right - 60 and size > 30:
            size -= 2
            f = self.book.get(size)
        f.draw(im, (60, 70), header, self.colour("blue"), "lm")
        if logo:
            paste_logo(im, logo, (W - 150, 24), 92)
        self.line(d, (50, 122), (W - 50, 124), self.muted, 4, 11, 1.5)
        d.rounded_rectangle([0, H - 46, W, H - 22], 6, fill=(168, 174, 182))
        for i, c in enumerate([(30, 30, 36), (28, 66, 190), (206, 34, 46), (16, 136, 72)]):
            x = W - 760 + i * 170
            d.rounded_rectangle([x, H - 66, x + 130, H - 40], 10, fill=c)
            d.polygon([(x + 130, H - 64), (x + 150, H - 53), (x + 130, H - 42)], fill=(225, 225, 220))
        if footer:
            self.book.get(28, False).draw(im, (60, H - 70), footer, self.muted, "lm")
        return im


class Cards(Theme):
    name = "cards"
    vibe = "Flat cards, blue header bar, Noto Sans"
    best_for = "Plain, no-frills explainers"
    board = (255, 250, 238)
    ink = (34, 40, 70)
    markers = {"black": (34, 40, 70), "blue": (40, 86, 214), "red": (225, 50, 50), "green": (22, 150, 80),
               "orange": (255, 140, 30), "purple": (122, 60, 186), "yellow": (220, 160, 0), "pink": (226, 68, 120)}

    def background(self, header, kind_label, footer, logo, *, kind=None, progress=None):
        W, H = self.W, self.H
        im = Image.new("RGB", (W, H), self.board)
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, W, 130], fill=self.colour("blue"))
        d.rectangle([0, 130, W, 142], fill=(255, 200, 40))
        self.book.get(50).draw(im, (60, 66), header, (255, 255, 255), "lm")
        if kind_label:
            f = self.book.get(38)
            lw = f.length(kind_label) + 50
            x1 = W - 60 - (120 if logo else 0)
            d.rounded_rectangle([x1 - lw, 36, x1, 100], 30, fill=(255, 255, 255))
            f.draw(im, (x1 - lw / 2, 68), kind_label, self.colour("blue"), "mm")
        if logo:
            paste_logo(im, logo, (W - 150, 20), 96)
        if footer:
            self.book.get(28, False).draw(im, (60, H - 40), footer, self.muted, "lm")
        return im


THEMES: dict[str, type[Theme]] = {"whiteboard": Whiteboard, "cards": Cards}


def register_theme(cls: type[Theme]) -> type[Theme]:
    THEMES[cls.name] = cls
    return cls


def theme_shows_progress(name: str) -> bool:
    cls = THEMES.get(name)
    return bool(cls and cls.shows_progress)


class UnknownThemeError(ConfigError):
    """A theme name that is not registered (a ConfigError, so the CLI prints it cleanly and exits 2)."""


def theme_names() -> list[str]:
    """Registered theme names in display order: the default first, the legacy whiteboard / cards last."""
    legacy = [n for n in ("whiteboard", "cards") if n in THEMES]  # the original looks go last
    rest = [n for n in THEMES if n != DEFAULT_THEME and n not in legacy]
    return [n for n in (DEFAULT_THEME,) if n in THEMES] + rest + legacy


def check_theme(name: str, where: str = "") -> str:
    """`name` if it is a registered theme, else UnknownThemeError with the valid names (ASCII only)."""
    if name in THEMES:
        return name
    near = difflib.get_close_matches(str(name), list(THEMES), n=1)
    hint = f" Did you mean '{near[0]}'?" if near else ""
    src = f" (from {where})" if where else ""
    raise UnknownThemeError(f"unknown theme '{name}'{src}.{hint} Valid themes: {', '.join(theme_names())}")


def resolve_theme(cli: str | None = None, episode: str | None = None, series: str | None = None,
                  style: str | None = None) -> str:
    """The theme a video uses; the most specific setting wins: CLI --theme > episode JSON "theme" >
    series / style `theme:` > DEFAULT_THEME. The winner is validated (unknown names raise UnknownThemeError)."""
    for value, where in ((cli, "--theme"), (episode, "the episode JSON"), (series, "the series file"),
                         (style, "style.yaml")):
        if value:
            return check_theme(str(value), where)
    return DEFAULT_THEME


def make_theme(name: str, book: FontBook, width: int, height: int) -> Theme:
    return THEMES[check_theme(name)](book, width, height)


def paste_logo(im: Image.Image, logo: Path, xy: tuple[int, int], size: int) -> None:
    lg = Image.open(logo).convert("RGB")
    w0, h0 = lg.size
    c = int(min(w0, h0) * .9)
    lg = lg.crop(((w0 - c) // 2, (h0 - c) // 2, (w0 + c) // 2, (h0 + c) // 2)).resize((size, size), Image.Resampling.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, size - 1, size - 1], fill=255)
    im.paste(lg, xy, mask)


from vlp.render import chai as _chai  # noqa: E402,F401  (registers chai_hybrid / chai_dark / chai_light)
from vlp.render import looks as _looks  # noqa: E402,F401  (registers masterji, amber_glow ... glass_purple)
