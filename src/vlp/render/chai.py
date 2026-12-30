"""ChaiCode themes: a modern, restrained "ChaiUI" look with one pale-cream highlight per block.

* chai_dark   warm near-black canvas, faint amber glow and a fading hexagon lattice, white bold Mukta headlines,
              1 px warm hairline cards, pale-cream highlights.
* chai_light  warm cream paper with a subtle warm glow, charcoal headlines, white hairline cards, soft cream
              highlight pills.
* chai_hybrid (default) uses ChaiCode Dark for concept / title / summary slides and ChaiCode Warm Light for
              worked examples, quizzes and step-by-step slides, so a dark slide says "new concept" and a light
              one says "let's solve". `mode_for` is the single place that maps slide kinds to a mode.

Both 1920x1080 backdrops are rendered once per size and cached (`backdrop`), so a multi-minute video never
recomputes the glow or the hex lattice per slide or frame. All shapes are anti-aliased vectors (vlp.render.shapes);
arrows and ticks are drawn, never taken from a font (Mukta has no arrow glyph).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from functools import lru_cache
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from vlp.render import shapes
from vlp.render.theme import HEADER_SEP, Colour, OptionStyle, Theme, paste_logo, register_theme

REF_W = 1920  # geometry below is designed for 1920 px wide frames and scaled for other sizes


def hex2rgb(c: str) -> Colour:
    c = c.lstrip("#")
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


@dataclass(frozen=True)
class Palette:
    name: str
    bg: Colour
    head: Colour
    body: Colour
    muted: Colour
    chip_stroke: Colour
    chip_text: Colour
    card_fill: Any
    card_stroke: Colour
    cream: Colour  # highlight ink on dark / pill text on light
    pill_fill: Colour | None  # soft pill behind [[x]] (None on dark: the cream ink is the highlight)
    green: Colour
    track: Colour
    prog: Colour
    tip_stroke: Colour
    tip_fill: Any
    accent_line: Colour
    colours: dict[str, Colour] = field(default_factory=dict)  # lesson colour names -> palette colours
    timer: dict[str, Any] = field(default_factory=dict)


DARK = Palette(
    name="dark", bg=hex2rgb("#0E0D0C"), head=hex2rgb("#FFFFFF"), body=hex2rgb("#CFC7BF"), muted=hex2rgb("#8F867D"),
    chip_stroke=hex2rgb("#3A332E"), chip_text=hex2rgb("#BDB3A9"), card_fill=(255, 245, 235, 9),
    card_stroke=hex2rgb("#2E2925"), cream=hex2rgb("#F3DFB8"), pill_fill=None, green=hex2rgb("#4ADE80"),
    track=hex2rgb("#262220"), prog=hex2rgb("#F3DFB8"), tip_stroke=hex2rgb("#4A3D2C"), tip_fill=(243, 223, 184, 12),
    accent_line=hex2rgb("#8A6F45"),
    colours={"black": hex2rgb("#E8E1D9"), "blue": hex2rgb("#FFFFFF"), "red": hex2rgb("#F3DFB8"),
             "green": hex2rgb("#4ADE80"), "orange": hex2rgb("#E3A85F"), "purple": hex2rgb("#D6C6A6"),
             "yellow": hex2rgb("#F3DFB8"), "pink": hex2rgb("#F29BB3")},
    timer={"fill": (22, 20, 18), "outline": hex2rgb("#F3DFB8"), "pie": hex2rgb("#4A3D2C"), "text": hex2rgb("#F3DFB8")},
)
LIGHT = Palette(
    name="light", bg=hex2rgb("#FBF8F3"), head=hex2rgb("#1A1715"), body=hex2rgb("#4E463F"), muted=hex2rgb("#8A7F74"),
    chip_stroke=hex2rgb("#D8CEC3"), chip_text=hex2rgb("#5C534A"), card_fill=(255, 254, 252, 255),
    card_stroke=hex2rgb("#E4DBD0"), cream=hex2rgb("#5A3E1B"), pill_fill=hex2rgb("#F4E6CE"), green=hex2rgb("#16A34A"),
    track=hex2rgb("#E8E0D6"), prog=hex2rgb("#B98A45"), tip_stroke=hex2rgb("#E3D2B4"), tip_fill=(248, 239, 224, 255),
    accent_line=hex2rgb("#C9A46A"),
    colours={"black": hex2rgb("#2B2622"), "blue": hex2rgb("#1A1715"), "red": hex2rgb("#8A5A12"),
             "green": hex2rgb("#15803D"), "orange": hex2rgb("#B4690E"), "purple": hex2rgb("#6B5E52"),
             "yellow": hex2rgb("#A8741A"), "pink": hex2rgb("#BE185D")},
    timer={"fill": (255, 255, 255), "outline": hex2rgb("#B98A45"), "pie": hex2rgb("#F4E6CE"), "text": hex2rgb("#5A3E1B")},
)

SLATE = replace(
    DARK, name="slate", bg=hex2rgb("#11151D"), head=hex2rgb("#FFF7EB"), body=hex2rgb("#E5E7EB"),
    muted=hex2rgb("#94A3B8"), chip_stroke=hex2rgb("#334155"), chip_text=hex2rgb("#CBD5E1"),
    card_fill=(255, 255, 255, 10), card_stroke=hex2rgb("#334155"), cream=hex2rgb("#FDE68A"),
    green=hex2rgb("#4ADE80"), track=hex2rgb("#1F2937"), prog=hex2rgb("#F5A623"),
    tip_stroke=hex2rgb("#F5A623"), tip_fill=(245, 166, 35, 28), accent_line=hex2rgb("#F5A623"),
    colours={"black": hex2rgb("#FFF7EB"), "blue": hex2rgb("#E5E7EB"), "red": hex2rgb("#FDA4AF"),
             "green": hex2rgb("#4ADE80"), "orange": hex2rgb("#FDE68A"), "purple": hex2rgb("#C7D2FE"),
             "yellow": hex2rgb("#FDE68A"), "pink": hex2rgb("#FDA4AF")},
    timer={"fill": (17, 21, 29), "outline": hex2rgb("#FDE68A"), "pie": hex2rgb("#3B3320"), "text": hex2rgb("#FFF7EB")},
)

# ---- which slide kinds use which mode (the one place this is decided)
DARK_KINDS = frozenset({"hook", "steps", "recap"})  # title/intro, concept/definition/rule rows + exam tip, summary
LIGHT_KINDS = frozenset({"flow", "mcq", "practice", "text"})  # step-by-step solving, quiz/practice, passages
MODES = ("dark", "light")


def mode_for(kind: str | None, slide: dict[str, Any] | None = None) -> str:
    """'dark' or 'light' for a slide. A slide can force a mode with "mode": "dark" | "light"."""
    forced = (slide or {}).get("mode")
    if forced in MODES:
        return str(forced)
    return "light" if kind in LIGHT_KINDS else "dark"


# ---------------------------------------------------------------- cached backdrops
def _glow(w: int, h: int, cx: float, cy: float, rx: float, ry: float, power: float) -> np.ndarray:
    ys = np.arange(h, dtype=np.float32)[:, None]
    xs = np.arange(w, dtype=np.float32)[None, :]
    t = np.hypot((xs - cx) / rx, (ys - cy) / ry)
    return (np.clip(1.0 - t, 0.0, 1.0) ** power).astype(np.float32)


def _hex_mask(w: int, h: int, alpha: int, size: float, fade_to: float, spread: float) -> np.ndarray:
    """Faint hexagon outlines fading out downwards and sideways, as a 0..1 float mask."""
    ss = 2
    layer = Image.new("L", (w * ss, h * ss), 0)
    d = ImageDraw.Draw(layer)
    dx, dy = 1.5 * size, math.sqrt(3) * size
    for c in range(-1, int(w / dx) + 3):
        for r in range(-1, int(fade_to / dy) + 3):
            x = c * dx
            y = r * dy + (dy / 2 if c % 2 else 0)
            fy = 1 - max(0.0, min(1.0, (y + 60) / (fade_to + 60)))
            fx = max(0.0, 1 - (abs(x - w / 2) / spread) ** 2)
            a = int(alpha * fy * fx)
            if a <= 0:
                continue
            pts = [((x + size * math.cos(math.radians(60 * k))) * ss, (y + size * math.sin(math.radians(60 * k))) * ss)
                   for k in range(6)]
            d.polygon(pts, outline=a, width=ss)
    small = layer.resize((w, h), Image.Resampling.BOX)
    return np.asarray(small, dtype=np.float32) / 255.0


@lru_cache(maxsize=8)
def backdrop(mode: str, w: int, h: int) -> Image.Image:
    """The full-frame canvas (glow, lattice, dither) for a mode. Cached: treat the result as read-only (copy it)."""
    k = w / REF_W
    arr = np.empty((h, w, 3), dtype=np.float32)
    if mode == "dark":
        arr[:] = DARK.bg
        arr += _glow(w, h, w / 2, -40 * k, 1050 * k, 620 * k, 1.8)[..., None] * (np.array([122, 78, 34], np.float32) * 0.42)
        arr += _glow(w, h, w / 2, -80 * k, 520 * k, 360 * k, 2.2)[..., None] * (np.array([201, 138, 69], np.float32) * 0.16)
        m = _hex_mask(w, h, 34, 44 * k, 760 * k, 1300 * k)[..., None]
        arr += (np.array(hex2rgb("#E8C9A0"), np.float32) - arr) * m
    elif mode == "light":
        arr[:] = LIGHT.bg
        a = _glow(w, h, w / 2, -60 * k, 1100 * k, 560 * k, 1.6)[..., None] * 0.7
        arr += (np.array(hex2rgb("#F1DDB8"), np.float32) - arr) * a
    elif mode == "slate":
        t = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
        top_c = np.array(hex2rgb("#11151D"), np.float32)
        bot_c = np.array(hex2rgb("#171D28"), np.float32)
        arr[:] = top_c * (1 - t) + bot_c * t
        amber = _glow(w, h, w * 0.92, -30 * k, 760 * k, 520 * k, 1.7)[..., None]
        arr += amber * (np.array([245, 166, 35], np.float32) * 0.16)
        indigo = _glow(w, h, w * 0.06, h + 30 * k, 720 * k, 500 * k, 1.7)[..., None]
        arr += indigo * (np.array([79, 70, 229], np.float32) * 0.14)
    else:
        raise ValueError(f"unknown chai mode '{mode}'")
    arr += np.random.default_rng(7).random((h, w, 1), dtype=np.float32) - 0.5  # dither: no gradient banding
    return Image.fromarray(np.clip(np.rint(arr), 0, 255).astype(np.uint8), "RGB")


def _target(d: ImageDraw.ImageDraw) -> Image.Image | None:
    return getattr(d, "_image", None)  # Pillow keeps the image an ImageDraw draws on


def _ellipsize(font: Any, text: str, max_w: float) -> str:
    if font.length(text) <= max_w:
        return text
    while text and font.length(text + "...") > max_w:
        text = text[:-1]
    return text.rstrip() + "..."


class ChaiTheme(Theme):
    """One ChaiCode mode (subclasses pick the palette)."""

    palette: Palette = DARK
    mode = "dark"
    smooth = True
    shows_progress = True
    panels = True  # layouts put a hairline card behind row lists
    underline_w = 4.0  # heading / title rule width (px at 1920)
    vibe = "ChaiCode single mode"

    def __init__(self, book: Any, width: int, height: int):
        super().__init__(book, width, height)
        p = self.palette
        self.board = p.bg
        self.ink = p.head
        self.muted = p.muted
        self.markers = dict(p.colours)
        self.highlight = p.pill_fill
        self.highlight_ink = p.cream
        self.k = width / REF_W

    # ---- colours
    @property
    def title_ink(self) -> Colour:
        return self.palette.head

    @property
    def subtitle_ink(self) -> Colour:
        return self.palette.body

    def option_style(self, v: int) -> OptionStyle:
        p = self.palette
        if v == 1:  # being read aloud
            return OptionStyle(text=p.head, stroke=p.accent_line, fill=p.tip_fill, width=3)
        if v == 2:  # the answer
            fill = p.pill_fill if p.pill_fill else p.tip_fill
            return OptionStyle(text=p.head, stroke=p.accent_line, fill=fill, width=3, check=p.green)
        if v == 3:  # the other options once the answer shows
            return OptionStyle(text=p.muted, stroke=p.card_stroke, fill=None, width=2)
        return OptionStyle(text=p.head, stroke=p.card_stroke, fill=None, width=2)

    def timer_style(self) -> dict[str, Any]:
        return dict(self.palette.timer)

    # ---- the cached full-frame canvas (subclasses with their own look override this)
    def canvas(self, w: int, h: int) -> Image.Image:
        """Read-only cached canvas for a frame of this size (copy before drawing on it)."""
        return backdrop(self.mode, w, h)

    def thumb_canvas(self, w: int, h: int) -> Image.Image:
        return self.canvas(w, h)

    def chip_look(self, index: int, kind_chip: bool = False) -> tuple[Any, Any, Any]:
        """(fill, stroke, text colour) of header chip `index` (kind_chip: the slide-type chip on the right)."""
        return None, self.palette.chip_stroke, self.palette.chip_text

    def _chrome(self, im: Image.Image, kind: str | None) -> None:
        """Extra per-slide decoration drawn before the chips (none for ChaiCode)."""

    # ---- primitives: crisp anti-aliased vectors
    def underline(self, d, x0, x1, y, col, w=6, seed=1):  # type: ignore[override]
        im = _target(d)
        if im is None:
            return super().underline(d, x0, x1, y, col, w, seed)
        shapes.line(im, [(x0, y), (x1, y)], self.palette.accent_line, self.underline_w)

    def arrow(self, d, p0, p1, col, w=7, seed=3):  # type: ignore[override]
        im = _target(d)
        if im is None:
            return super().arrow(d, p0, p1, col, w, seed)
        shapes.arrow(im, p0, p1, col, 4, 22)

    def ellipse(self, d, box, col, w=6, seed=5):  # type: ignore[override]
        im = _target(d)
        if im is None:
            return super().ellipse(d, box, col, w, seed)
        radius = min((box[3] - box[1]) / 2, 64 * self.k)
        shapes.rrect(im, box, radius, fill=self.palette.tip_fill, outline=col, width=2.5)

    def box(self, d, box, col, w=6, seed=9, fill=None):  # type: ignore[override]
        """A hairline card with an explicit stroke `col` and width `w` (option states) and optional fill."""
        im = _target(d)
        if im is None:
            return super().box(d, box, col, w, seed, fill)
        radius = min(22 * self.k, (box[3] - box[1]) / 2)
        shapes.rrect(im, box, radius, fill=fill, outline=col, width=min(w, 3))

    def card(self, d, box, col, seed=9, tip=False):  # type: ignore[override]
        """Neutral hairline card; `tip` gives the warm tinted card used for exam tips and the next-lesson box."""
        im = _target(d)
        if im is None:
            return super().card(d, box, col, seed, tip)
        p = self.palette
        stroke, fill = (p.tip_stroke, p.tip_fill) if tip else (p.card_stroke, p.card_fill)
        shapes.rrect(im, box, min(22 * self.k, (box[3] - box[1]) / 2), fill=fill, outline=stroke, width=2)

    def panel(self, im: Image.Image, box: tuple[float, float, float, float], dividers: list[float]) -> None:
        """A big hairline card with thin dividers (behind a list of rows)."""
        p = self.palette
        shapes.rrect(im, box, 24 * self.k, fill=p.card_fill, outline=p.card_stroke, width=2)
        for y in dividers:
            shapes.line(im, [(box[0] + 28, y), (box[2] - 28, y)], p.card_stroke, 1.5, round_caps=False)

    # ---- full-frame background: canvas + chips + footer progress bar
    def background(self, header, kind_label, footer, logo, *, kind=None, progress=None):  # type: ignore[override]
        p, W, H, X0, X1, k = self.palette, self.W, self.H, self.X0, self.X1, self.k
        im = self.canvas(W, H).copy()
        self._chrome(im, kind)
        top, ch = 44 * k, 46 * k
        right = float(X1)
        if logo:
            size = int(64 * k)
            paste_logo(im, logo, (X1 - size, int(top - 9 * k)), size)
            shapes.circle(im, X1 - size / 2, top - 9 * k + size / 2, size / 2, outline=p.chip_stroke, width=2)
            right -= size + 20 * k
        f = self.book.get(int(26 * k), False)

        def chip(x: float, text: str, dot: Colour | None = None, align_right: bool = False, index: int = 0) -> float:
            tw = f.length(text)
            wd = tw + 2 * 22 * k + (22 * k if dot else 0)
            if align_right:
                x -= wd
            fill, stroke, ink = self.chip_look(index, kind_chip=align_right)
            shapes.rrect(im, (x, top, x + wd, top + ch), ch / 2, fill=fill, outline=stroke, width=1.6)
            tx = x + 22 * k
            if dot:
                shapes.circle(im, tx + 6 * k, top + ch / 2, 6 * k, fill=dot)
                tx += 22 * k
            f.draw(im, (tx, top + ch / 2), text, ink, "lm")
            return wd

        if kind_label:
            kind_label = _ellipsize(f, kind_label, 380 * k)
            right -= chip(right, kind_label, dot=getattr(self, 'chip_dot', None) or p.green, align_right=True) + 14 * k
        x = float(X0)
        room = right - X0
        for n, part in enumerate([s for s in header.split(HEADER_SEP) if s.strip()]):
            part = _ellipsize(f, part, max(60 * k, room - 44 * k))
            wd = f.length(part) + 44 * k
            if x + wd > right and x > X0:
                break
            x += chip(x, part, index=n) + 14 * k
            room = right - x
        self._footer(im, footer, progress)
        return im

    def _footer(self, im: Image.Image, footer: str, progress: tuple[int, int] | None) -> None:
        p, H, X0, X1, k = self.palette, self.H, self.X0, self.X1, self.k
        y = H - 46 * k
        f = self.book.get(int(24 * k), False)
        right = float(X1)
        if footer:
            footer = _ellipsize(f, footer, 520 * k)
            fw = f.length(footer)
            f.draw(im, (X1 - fw, y), footer, p.muted, "lm")
            right = X1 - fw - 40 * k
        if progress:
            i, n = progress
            label = f"{i:02d} / {n:02d}"
            f.draw(im, (X0, y), label, p.muted, "lm")
            x0 = X0 + f.length(label) + 28 * k
            if right - x0 > 80 * k:
                shapes.rrect(im, (x0, y - 3 * k, right, y + 3 * k), 3 * k, fill=p.track)
                done = x0 + (right - x0) * max(0.0, min(1.0, i / max(1, n)))
                shapes.rrect(im, (x0, y - 3 * k, done, y + 3 * k), 3 * k, fill=p.prog)


@register_theme
class ChaiDark(ChaiTheme):
    name = "chai_dark"
    vibe = "ChaiCode Dark: warm near-black, hex glow, cream highlights"
    best_for = "Premium look; Class 7-10, Balvaidnyanik, NMMS"
    palette = DARK
    mode = "dark"


@register_theme
class ChaiLight(ChaiTheme):
    name = "chai_light"
    vibe = "ChaiCode Warm Light: cream paper, charcoal ink"
    best_for = "Bright phones/TVs; Class 4-6 worked examples"
    palette = LIGHT
    mode = "light"


class ChaiSlate(ChaiTheme):
    """ChaiCode Dark Slate: slate gradient, amber + indigo glows, light text."""

    name = "chai_slate"
    vibe = "ChaiCode Dark Slate: slate gradient with warm amber and indigo glow"
    best_for = "Default look for every stage, class and subject"
    palette = SLATE
    mode = "slate"
    font_theme = "chai_hybrid"


@register_theme
class ChaiHybrid(ChaiDark):
    """ChaiCode Dark + ChaiCode Warm Light, picked per slide by `mode_for`."""

    name = "chai_hybrid"
    mode = "dark"
    vibe = "Dark concept/summary slides + warm-light worked examples"
    best_for = "Default; long lessons alternating concept and solving"

    def __init__(self, book: Any, width: int, height: int):
        super().__init__(book, width, height)
        self.modes: dict[str, ChaiTheme] = {"dark": ChaiDark(book, width, height), "light": ChaiLight(book, width, height),
                                            "slate": ChaiSlate(book, width, height)}

    def for_kind(self, kind: str | None, slide: dict[str, Any] | None = None) -> Theme:
        return self.modes["slate"]  # ChaiCode Dark Slate on every stage

    def background(self, header, kind_label, footer, logo, *, kind=None, progress=None):  # type: ignore[override]
        return self.for_kind(kind).background(header, kind_label, footer, logo, kind=kind, progress=progress)


def backdrop_cache_info() -> Any:
    return backdrop.cache_info()


__all__ = ["ChaiDark", "ChaiHybrid", "ChaiLight", "ChaiTheme", "backdrop", "backdrop_cache_info", "mode_for"]


def _study_palette(base: Palette, name: str, paper: str, ink: str, accent: str, tint: str) -> Palette:
    dark = base is DARK
    bg, text, key, soft = map(hex2rgb, (paper, ink, accent, tint))
    return replace(
        base, name=name, bg=bg, head=text, body=text, chip_text=text, chip_stroke=key,
        muted=hex2rgb("#C6D9D6" if dark else "#485568"),
        cream=key, pill_fill=None if dark else soft, accent_line=key, prog=key, track=soft,
        # Circled answers are painted over existing text, so keep the tint transparent.
        tip_fill=(*soft, 28), tip_stroke=key, card_fill=soft if dark else (255, 255, 255),
        card_stroke=key, colours={**base.colours, "black": text, "blue": text, "orange": key},
        timer={"fill": bg, "outline": key, "pie": soft, "text": text},
    )


class StudyTheme(ChaiTheme):
    """Use Chai typography and scene layouts on a quiet, solid writing surface."""

    font_theme = "chai_hybrid"

    def canvas(self, w: int, h: int) -> Image.Image:
        return Image.new("RGB", (w, h), self.palette.bg)


@register_theme
class ForestStudy(StudyTheme):
    name = "forest_study"
    mode = "dark"
    vibe = "Forest green with ivory type and yellow emphasis"
    best_for = "Teacher-led explanations and grammar"
    palette = _study_palette(DARK, name, "#103B34", "#FFFBE9", "#FFE080", "#205049")


@register_theme
class ClearSky(StudyTheme):
    name = "clear_sky"
    mode = "light"
    vibe = "Cool white with crisp blue headings and highlights"
    best_for = "Daytime viewing and worked examples"
    palette = _study_palette(LIGHT, name, "#F6FAFF", "#102B50", "#004DA8", "#D8ECFF")


@register_theme
class LightWhiteboard(ChaiTheme):
    """Bright notebook grid-paper whiteboard with cheerful yellow/sky-blue accents and crisp dark ink."""

    name = "light_whiteboard"
    mode = "light"
    vibe = "Bright grid-paper whiteboard with bold dark ink, sunny amber and sky-blue accents"
    best_for = "Class 4-8 scholarship, maths, and IQ lessons with high visual clarity"
    font_theme = "chai_hybrid"
    palette = replace(
        LIGHT,
        name="light_whiteboard",
        bg=hex2rgb("#FFFDF7"),
        head=hex2rgb("#0F172A"),
        body=hex2rgb("#1E293B"),
        chip_text=hex2rgb("#0F172A"),
        chip_stroke=hex2rgb("#F59E0B"),
        muted=hex2rgb("#475569"),
        cream=hex2rgb("#FEF3C7"),
        pill_fill=hex2rgb("#FEF3C7"),
        accent_line=hex2rgb("#F59E0B"),
        prog=hex2rgb("#0284C7"),
        track=hex2rgb("#E2E8F0"),
        tip_fill=(*hex2rgb("#FEF3C7"), 210),
        tip_stroke=hex2rgb("#D97706"),
        card_fill=hex2rgb("#FFFFFF"),
        card_stroke=hex2rgb("#0F172A"),
        colours={
            **LIGHT.colours,
            "black": hex2rgb("#0F172A"),
            "blue": hex2rgb("#0284C7"),
            "orange": hex2rgb("#D97706"),
            "green": hex2rgb("#15803D"),
            "red": hex2rgb("#DC2626"),
        },
        timer={
            "fill": hex2rgb("#FFFFFF"),
            "outline": hex2rgb("#0284C7"),
            "pie": hex2rgb("#BAE6FD"),
            "text": hex2rgb("#0F172A"),
        },
    )

    def canvas(self, w: int, h: int) -> Image.Image:
        im = Image.new("RGB", (w, h), self.palette.bg)
        d = ImageDraw.Draw(im)
        grid = hex2rgb("#EFECE2")
        step = 48
        for gx in range(0, w, step):
            d.line([(gx, 0), (gx, h)], fill=grid, width=1)
        for gy in range(0, h, step):
            d.line([(0, gy), (w, gy)], fill=grid, width=1)
        return im


@register_theme
class LilacNotes(StudyTheme):
    name = "lilac_notes"
    mode = "light"
    vibe = "Soft lavender paper with plum ink and rose highlights"
    best_for = "Reading passages and early vocabulary"
    palette = _study_palette(LIGHT, name, "#F5F0FF", "#342046", "#842351", "#FFDEEB")


@register_theme
class ExamFocus(StudyTheme):
    name = "exam_focus"
    mode = "dark"
    vibe = "High-contrast midnight navy with bright cyan cues"
    best_for = "Timed questions and exam revision"
    palette = _study_palette(DARK, name, "#071328", "#FFFFFF", "#6CEBFF", "#193352")
