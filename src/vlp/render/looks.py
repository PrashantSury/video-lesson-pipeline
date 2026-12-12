"""Extra selectable themes built on the ChaiCode machinery (vlp.render.chai): same layouts, hairline cards,
chips and progress footer, each with its own palette, cached canvas and a few signature touches.

* masterji         warm-dark canvas, bold white headlines with MasterJi's orange underline under the key phrase,
                   curved hand-drawn orange arrows between steps, orange EXAM TRICK cards, slashed-out MCQ options.
* amber_glow       (A) black-amber canvas with a warm radial halo and orbital line, glowing amber card outlines.
* editorial_cream  (B) cream/peach paper with terracotta watercolour washes, navy ink, terracotta badges.
* classroom        (C) periwinkle canvas with soft blobs, a bold indigo header banner, white cards, pastel pills.
* neon_blue        (D) cyber-navy canvas with light streaks, glowing cyan neon borders and chips.
* chalkboard       (E) green chalkboard with chalk-dust grain, a double chalk frame, chalk underlines.
* glass_purple     (F) purple-magenta gradient with translucent waves, frosted glass cards, neon-pink bars.

Every canvas is built once per (theme, width, height[, variant]) and cached (`canvas`), exactly like the ChaiCode
backdrops, so a long video never recomputes glows, washes or grain. Shapes are anti-aliased vectors; arrows and
ticks are drawn, never taken from a font.
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from vlp.render import shapes
from vlp.render.chai import REF_W, ChaiTheme, Palette, _target, hex2rgb
from vlp.render.theme import OptionStyle, Theme, register_theme

H = hex2rgb


def _pal(name: str, **kw: Any) -> Palette:
    return Palette(name=name, **kw)


MASTERJI = _pal(
    "masterji", bg=H("#11100F"), head=H("#FFFFFF"), body=H("#D6D0C8"), muted=H("#8C857C"), chip_stroke=H("#3A3430"),
    chip_text=H("#C9C1B8"), card_fill=(255, 250, 245, 10), card_stroke=H("#2F2A26"), cream=H("#FFFFFF"),
    pill_fill=None, green=H("#4ADE80"), track=H("#2A2522"), prog=H("#F97316"), tip_stroke=H("#F97316"),
    tip_fill=(249, 115, 22, 22), accent_line=H("#F97316"),
    colours={"black": H("#EDE8E2"), "blue": H("#FFFFFF"), "red": H("#F97316"), "green": H("#4ADE80"),
             "orange": H("#F97316"), "purple": H("#FDBA74"), "yellow": H("#FCD34D"), "pink": H("#F9A8D4")},
    timer={"fill": (24, 22, 20), "outline": H("#F97316"), "pie": (90, 45, 15), "text": H("#FDBA74")},
)
AMBER = _pal(
    "amber_glow", bg=H("#0B0502"), head=H("#FFF4E0"), body=H("#F2D9B8"), muted=H("#A8825A"), chip_stroke=H("#6B3D12"),
    chip_text=H("#FFD9A0"), card_fill=(255, 140, 26, 12), card_stroke=H("#F59E0B"), cream=H("#FFC46B"),
    pill_fill=None, green=H("#A3E635"), track=H("#2A1608"), prog=H("#FF8C1A"), tip_stroke=H("#FF8C1A"),
    tip_fill=(255, 140, 26, 30), accent_line=H("#FF8C1A"),
    colours={"black": H("#FFE9C7"), "blue": H("#FFF4E0"), "red": H("#FF8C1A"), "green": H("#A3E635"),
             "orange": H("#F59E0B"), "purple": H("#FFC46B"), "yellow": H("#FCD34D"), "pink": H("#FDA4AF")},
    timer={"fill": (26, 12, 3), "outline": H("#FF8C1A"), "pie": (110, 52, 8), "text": H("#FFC46B")},
)
CREAM = _pal(
    "editorial_cream", bg=H("#FBF2E6"), head=H("#14213D"), body=H("#3A4256"), muted=H("#8A7F74"),
    chip_stroke=H("#D9C3AE"), chip_text=H("#14213D"), card_fill=(255, 252, 247, 235), card_stroke=H("#CDB8A3"),
    cream=H("#14213D"), pill_fill=H("#F6D5C2"), green=H("#2F7D4F"), track=H("#EADCCB"), prog=H("#C8643C"),
    tip_stroke=H("#E8A885"), tip_fill=(250, 228, 212, 255), accent_line=H("#C8643C"),
    colours={"black": H("#1F2A44"), "blue": H("#14213D"), "red": H("#C8643C"), "green": H("#2F7D4F"),
             "orange": H("#D97745"), "purple": H("#5B4B8A"), "yellow": H("#B7791F"), "pink": H("#B83280")},
    timer={"fill": (255, 252, 247), "outline": H("#C8643C"), "pie": H("#F6D5C2"), "text": H("#14213D")},
)
CLASSROOM = _pal(
    "classroom", bg=H("#E8ECFF"), head=H("#2E3192"), body=H("#3B3F6B"), muted=H("#7A7FA8"),
    chip_stroke=(255, 255, 255, 150), chip_text=H("#FFFFFF"), card_fill=(255, 255, 255, 255), card_stroke=H("#C9D0FF"),
    cream=H("#2E3192"), pill_fill=H("#FFD166"), green=H("#10B981"), track=H("#CDD3F7"), prog=H("#FF7EB6"),
    tip_stroke=H("#FFD166"), tip_fill=(255, 244, 210, 255), accent_line=H("#FF7EB6"),
    colours={"black": H("#2B2F5E"), "blue": H("#2E3192"), "red": H("#E2558F"), "green": H("#0E9F6E"),
             "orange": H("#E07A12"), "purple": H("#6C4AD9"), "yellow": H("#B88500"), "pink": H("#E2558F")},
    timer={"fill": (255, 255, 255), "outline": H("#2E3192"), "pie": H("#FFD166"), "text": H("#2E3192")},
)
NEON = _pal(
    "neon_blue", bg=H("#030B1E"), head=H("#FFFFFF"), body=H("#BFD7F2"), muted=H("#6283AE"), chip_stroke=H("#1D9BF0"),
    chip_text=H("#9BEBFF"), card_fill=(0, 212, 255, 10), card_stroke=H("#00D4FF"), cream=H("#5CE1FF"),
    pill_fill=None, green=H("#34F5A4"), track=H("#0E2244"), prog=H("#00D4FF"), tip_stroke=H("#1D9BF0"),
    tip_fill=(29, 155, 240, 28), accent_line=H("#00D4FF"),
    colours={"black": H("#DCEBFF"), "blue": H("#FFFFFF"), "red": H("#00D4FF"), "green": H("#34F5A4"),
             "orange": H("#FFB347"), "purple": H("#A99CFF"), "yellow": H("#FFE066"), "pink": H("#FF6BD6")},
    timer={"fill": (6, 20, 46), "outline": H("#00D4FF"), "pie": (14, 58, 107), "text": H("#9BEBFF")},
)
CHALK = _pal(
    "chalkboard", bg=H("#163829"), head=H("#F4F1DF"), body=H("#E4E0C8"), muted=H("#A3B8A7"), chip_stroke=H("#7E9A85"),
    chip_text=H("#E9E4C8"), card_fill=(244, 241, 223, 10), card_stroke=H("#8FA894"), cream=H("#E9D985"),
    pill_fill=None, green=H("#A8E6A1"), track=H("#24503A"), prog=H("#E9D985"), tip_stroke=H("#E9D985"),
    tip_fill=(233, 217, 133, 22), accent_line=H("#E9D985"),
    colours={"black": H("#F4F1DF"), "blue": H("#F4F1DF"), "red": H("#F7A7A0"), "green": H("#A8E6A1"),
             "orange": H("#F6C177"), "purple": H("#CDBCF5"), "yellow": H("#E9D985"), "pink": H("#F7A7C4")},
    timer={"fill": (22, 56, 41), "outline": H("#E9D985"), "pie": (44, 90, 67), "text": H("#E9D985")},
)
GLASS = _pal(
    "glass_purple", bg=H("#2A144B"), head=H("#FFFFFF"), body=H("#EADCF7"), muted=H("#C4AEDD"),
    chip_stroke=(255, 255, 255, 110), chip_text=H("#F3E8FF"), card_fill=(255, 255, 255, 30),
    card_stroke=(255, 255, 255, 105), cream=H("#FFB3CF"), pill_fill=None, green=H("#6EF3B0"),
    track=(255, 255, 255, 45), prog=H("#FF6B9D"), tip_stroke=H("#FF6B9D"), tip_fill=(255, 107, 157, 36),
    accent_line=H("#FF6B9D"),
    colours={"black": H("#F5EDFF"), "blue": H("#FFFFFF"), "red": H("#FF6B9D"), "green": H("#6EF3B0"),
             "orange": H("#FFB86B"), "purple": H("#E2C6FF"), "yellow": H("#FDE68A"), "pink": H("#FF6B9D")},
    timer={"fill": (60, 30, 92), "outline": H("#FF6B9D"), "pie": (122, 52, 124), "text": H("#FFFFFF")},
)
PALETTES = {p.name: p for p in (MASTERJI, AMBER, CREAM, CLASSROOM, NEON, CHALK, GLASS)}
PASTELS = (H("#FF7EB6"), H("#FFD166"), H("#6EE7B7"), H("#7DD3FC"))  # classroom pills: coral, yellow, mint, sky


# ---------------------------------------------------------------- canvas helpers (numpy, float 0..255)
def _grid(w: int, h: int) -> tuple[np.ndarray, np.ndarray]:
    return np.arange(w, dtype=np.float32)[None, :], np.arange(h, dtype=np.float32)[:, None]


def _radial(w: int, h: int, cx: float, cy: float, rx: float, ry: float, power: float = 1.6) -> np.ndarray:
    xs, ys = _grid(w, h)
    t = np.hypot((xs - cx) / rx, (ys - cy) / ry)
    return (np.clip(1.0 - t, 0.0, 1.0) ** power).astype(np.float32)


def _mix(arr: np.ndarray, colour: Any, amount: np.ndarray | float) -> None:
    a = amount[..., None] if isinstance(amount, np.ndarray) else amount
    arr += (np.array(colour[:3], np.float32) - arr) * a


def _vgrad(w: int, h: int, top: Any, bottom: Any) -> np.ndarray:
    t = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    return np.broadcast_to(np.array(top, np.float32) * (1 - t) + np.array(bottom, np.float32) * t, (h, w, 3)).copy()


def _smooth_noise(w: int, h: int, cells: int, seed: int) -> np.ndarray:
    """Low-frequency 0..1 noise (bicubic-upscaled random grid)."""
    rng = np.random.default_rng(seed)
    gw, gh = cells, max(2, int(cells * h / max(1, w)))
    small = Image.fromarray((rng.random((gh, gw)) * 255).astype(np.uint8), "L")
    return np.asarray(small.resize((w, h), Image.BICUBIC), dtype=np.float32) / 255.0


def _layer_mask(w: int, h: int, paint: Any, blur: float = 0, ss: int = 2) -> np.ndarray:
    """Draw with PIL on a supersampled L layer (via `paint(draw, ss)`), return a 0..1 mask."""
    layer = Image.new("L", (w * ss, h * ss), 0)
    paint(ImageDraw.Draw(layer), ss)
    small = layer.resize((w, h), Image.BOX)
    if blur:
        small = small.filter(ImageFilter.GaussianBlur(blur))
    return np.asarray(small, dtype=np.float32) / 255.0


def _finish(arr: np.ndarray, seed: int = 7, grain: float = 1.0) -> Image.Image:
    h, w = arr.shape[:2]
    arr += (np.random.default_rng(seed).random((h, w, 1), dtype=np.float32) - 0.5) * grain  # no gradient banding
    return Image.fromarray(np.clip(np.rint(arr), 0, 255).astype(np.uint8), "RGB")


# ---------------------------------------------------------------- one canvas per theme
def _masterji(w: int, h: int, k: float) -> np.ndarray:
    arr = np.empty((h, w, 3), np.float32)
    arr[:] = MASTERJI.bg
    _mix(arr, H("#3A2414"), _radial(w, h, w * .18, -60 * k, 1100 * k, 640 * k, 2.0) * .55)
    _mix(arr, H("#2A1A10"), _radial(w, h, w * .95, h + 80 * k, 900 * k, 520 * k, 2.0) * .45)
    _mix(arr, (0, 0, 0), (1 - _radial(w, h, w / 2, h / 2, w * .85, h * .9, 0.8)) * .35)  # soft vignette
    xs, ys = _grid(w, h)  # a faint dot grid, like squared paper in the dark
    step = 48 * k
    dots = ((np.abs((xs % step) - step / 2) < .9) & (np.abs((ys % step) - step / 2) < .9)).astype(np.float32)
    _mix(arr, H("#F97316"), dots * .07)
    return arr


def _amber(w: int, h: int, k: float) -> np.ndarray:
    arr = _vgrad(w, h, H("#0B0502"), H("#1A0B03"))
    _mix(arr, H("#FF8C1A"), _radial(w, h, w * .78, h * .18, 820 * k, 620 * k, 2.2) * .42)
    _mix(arr, H("#F59E0B"), _radial(w, h, w * .78, h * .18, 330 * k, 260 * k, 2.4) * .30)
    _mix(arr, H("#7A2E05"), _radial(w, h, w * .1, h * 1.05, 900 * k, 420 * k, 2.0) * .35)

    def orbit(d: ImageDraw.ImageDraw, ss: int) -> None:
        cx, cy = w * .78 * ss, h * .18 * ss
        for rx, ry, wd in ((760, 250, 2.2), (980, 330, 1.4)):
            d.ellipse([cx - rx * k * ss, cy - ry * k * ss, cx + rx * k * ss, cy + ry * k * ss], outline=255,
                      width=max(1, int(wd * ss)))
    m = _layer_mask(w, h, orbit)
    _mix(arr, H("#FFB347"), m * .55 * (0.25 + _radial(w, h, w * .78, h * .18, 1300 * k, 900 * k, 1.0)))
    _mix(arr, H("#FFB347"), _layer_mask(w, h, orbit, blur=6 * k) * .35)
    return arr


def _cream(w: int, h: int, k: float) -> np.ndarray:
    arr = np.empty((h, w, 3), np.float32)
    arr[:] = CREAM.bg
    _mix(arr, H("#FFF8EE"), _radial(w, h, w / 2, h * .35, w * .7, h * .7, 1.2) * .6)
    n1, n2 = _smooth_noise(w, h, 9, 3), _smooth_noise(w, h, 22, 5)
    for cx, cy, rx, ry in ((-80 * k, -60 * k, 760 * k, 480 * k), (w + 60 * k, h + 80 * k, 820 * k, 520 * k)):
        wash = _radial(w, h, cx, cy, rx, ry, 0.9)
        wash = np.clip(wash * (0.6 + 0.9 * n1) - 0.10 * n2, 0, 1)  # uneven, pigment-like edge
        edge = np.clip(1 - np.abs(wash - 0.18) / 0.06, 0, 1) * (wash > 0)  # darker dried rim
        _mix(arr, H("#E8A885"), np.clip(wash * 1.35, 0, .85))
        _mix(arr, H("#C8643C"), edge * .22)
    fiber = _smooth_noise(w, h, 260, 11)
    arr -= (fiber[..., None] - .5) * 6  # paper grain
    return arr


def _classroom(w: int, h: int, k: float, banner_kind: str | None) -> np.ndarray:
    arr = np.empty((h, w, 3), np.float32)
    arr[:] = CLASSROOM.bg

    def blobs(d: ImageDraw.ImageDraw, ss: int) -> None:
        for cx, cy, r in ((w + 60 * k, h * .55, 330 * k), (-90 * k, h * .92, 300 * k), (w * .62, h + 160 * k, 240 * k)):
            d.ellipse([(cx - r) * ss, (cy - r) * ss, (cx + r) * ss, (cy + r) * ss], fill=255)
    m = _layer_mask(w, h, blobs)
    _mix(arr, H("#D5DBFF"), m)

    def dots(d: ImageDraw.ImageDraw, ss: int) -> None:
        for cx, cy, r in ((w * .9, h * .9, 14 * k), (w * .05, h * .48, 10 * k), (w * .95, h * .32, 9 * k)):
            d.ellipse([(cx - r) * ss, (cy - r) * ss, (cx + r) * ss, (cy + r) * ss], fill=255)
    _mix(arr, H("#FF7EB6"), _layer_mask(w, h, dots) * .55)
    if banner_kind is None:
        return arr
    bottom = (252 if banner_kind == "tall" else 116) * k

    def banner(d: ImageDraw.ImageDraw, ss: int) -> None:
        d.rounded_rectangle([18 * k * ss, 14 * k * ss, (w - 18 * k) * ss, bottom * ss], radius=int(36 * k * ss), fill=255)
    _mix(arr, (30, 32, 110), _layer_mask(w, h, lambda d, ss: d.rounded_rectangle(
        [18 * k * ss, 22 * k * ss, (w - 18 * k) * ss, (bottom + 8 * k) * ss], radius=int(36 * k * ss), fill=255),
        blur=10 * k) * .22)  # soft shadow under the banner
    bm = _layer_mask(w, h, banner)
    band = _vgrad(w, h, H("#3A3DA8"), H("#2E3192"))
    arr += (band - arr) * bm[..., None]
    sheen = _radial(w, h, w * .2, 0, w * .5, bottom * 1.2, 1.5)
    _mix(arr, H("#5A5FD0"), sheen * bm * .35)
    return arr


def _neon(w: int, h: int, k: float) -> np.ndarray:
    arr = _vgrad(w, h, H("#061433"), H("#030B1E"))
    _mix(arr, H("#1D9BF0"), _radial(w, h, w / 2, -120 * k, 1200 * k, 640 * k, 2.0) * .34)
    _mix(arr, H("#00D4FF"), _radial(w, h, w * .5, -60 * k, 420 * k, 260 * k, 2.4) * .22)
    _mix(arr, H("#3B1D9B"), _radial(w, h, w * 1.02, h * 1.02, 900 * k, 520 * k, 2.0) * .35)

    def streaks(d: ImageDraw.ImageDraw, ss: int) -> None:
        for x0, wd, a in ((-.05, 3, 255), (.12, 1.5, 170), (.55, 2.2, 220), (.74, 1.2, 150), (.9, 2.6, 200)):
            sx = x0 * w
            d.line([(sx * ss, -20 * ss), ((sx + h * .55) * ss, (h + 20) * ss)], fill=a, width=max(1, int(wd * k * ss)))
    m = _layer_mask(w, h, streaks, blur=2.5 * k)
    fade = _radial(w, h, w / 2, 0, w * .9, h * 1.1, 1.0)
    _mix(arr, H("#38BDF8"), m * .22 * (0.35 + fade))
    xs, ys = _grid(w, h)  # faint perspective-free tech grid
    step = 64 * k
    grid = ((xs % step) < 1.0) | ((ys % step) < 1.0)
    _mix(arr, H("#1D9BF0"), grid.astype(np.float32) * .05 * (1 - _radial(w, h, w / 2, h / 2, w * .35, h * .35, 1.0)))
    return arr


def _chalk(w: int, h: int, k: float) -> np.ndarray:
    arr = np.empty((h, w, 3), np.float32)
    arr[:] = CHALK.bg
    _mix(arr, H("#1D4733"), _radial(w, h, w / 2, h * .45, w * .75, h * .8, 1.0) * .7)
    _mix(arr, (8, 24, 16), (1 - _radial(w, h, w / 2, h / 2, w * .8, h * .85, 0.7)) * .45)
    smudge = _smooth_noise(w, h, 7, 21) * _smooth_noise(w, h, 15, 23)
    _mix(arr, H("#F4F1DF"), np.clip(smudge - .25, 0, 1) * .10)  # old erased chalk clouds
    rng = np.random.default_rng(31)
    dust = rng.random((h, w), dtype=np.float32)
    _mix(arr, H("#F4F1DF"), (dust > .9965).astype(np.float32) * .30)  # chalk-dust specks
    arr += (rng.random((h, w, 1), dtype=np.float32) - .5) * 7  # board grain

    def frame(d: ImageDraw.ImageDraw, ss: int) -> None:
        for inset, wd in ((14, 2.4), (23, 1.4)):
            x0, y0, x1, y1 = inset * k, inset * k, w - inset * k, h - inset * k
            d.rectangle([x0 * ss, y0 * ss, x1 * ss, y1 * ss], outline=255, width=max(1, int(wd * k * ss)))
    fm = _layer_mask(w, h, frame) * (0.55 + 0.45 * _smooth_noise(w, h, 60, 41))  # uneven chalk pressure
    _mix(arr, H("#F4F1DF"), fm * .55)
    return arr


def _glass(w: int, h: int, k: float) -> np.ndarray:
    xs, ys = _grid(w, h)
    t = np.clip((xs / w * .65 + ys / h * .35), 0, 1)[..., None]
    a, b, c = (np.array(H(x), np.float32) for x in ("#2A144B", "#5B2378", "#8C2D7B"))
    arr = np.where(t < .5, a + (b - a) * (t / .5), b + (c - b) * ((t - .5) / .5)).astype(np.float32)
    arr = np.broadcast_to(arr, (h, w, 3)).copy()
    _mix(arr, H("#FF6B9D"), _radial(w, h, w * .92, h * .1, 700 * k, 480 * k, 2.0) * .22)
    _mix(arr, H("#6D5BFF"), _radial(w, h, w * .05, h * .95, 760 * k, 520 * k, 2.0) * .22)
    for base, amp, freq, phase, fill, line in ((.70, 60, 1.3, .4, .07, .30), (.80, 48, 1.8, 2.1, .08, .22),
                                                (.90, 36, 2.4, 4.0, .09, .16)):
        y = h * base + amp * k * np.sin(xs / w * math.pi * 2 * freq * .5 + phase)
        below = np.clip((ys - y) / (6 * k), 0, 1)
        _mix(arr, H("#FFFFFF"), below * fill)
        _mix(arr, H("#FFD6E7"), np.exp(-((ys - y) / (2.2 * k)) ** 2) * line)
    return arr


BUILDERS = {"masterji": _masterji, "amber_glow": _amber, "editorial_cream": _cream, "neon_blue": _neon,
            "chalkboard": _chalk, "glass_purple": _glass}


@lru_cache(maxsize=32)
def canvas(name: str, w: int, h: int, variant: str = "") -> Image.Image:
    """The full-frame canvas of a theme (cached per name, size and variant: treat it as read-only, copy it)."""
    k = w / REF_W
    if name == "classroom":
        arr = _classroom(w, h, k, {"banner": "tall", "": "short"}.get(variant))
    elif name in BUILDERS:
        arr = BUILDERS[name](w, h, k)
    else:
        raise ValueError(f"no canvas for theme '{name}'")
    return _finish(arr)


def canvas_cache_info() -> Any:
    return canvas.cache_info()


# ---------------------------------------------------------------- the theme classes
class LookTheme(ChaiTheme):
    """A ChaiCode-style theme with its own canvas and optional glow / shadow / chalk / accent-bar effects."""

    glow: Any = None  # neon halo colour around cards (None: no glow)
    glow_strength = 0.9
    shadow: Any = None  # soft drop shadow colour under cards
    tip_bar: Any = None  # accent bar on the left edge of tip / exam-trick cards
    strike: Any = None  # slash across eliminated MCQ options
    chalky = False  # rough chalk strokes for underlines and arrows
    curved = False  # curved hand-drawn arrows
    flow_arrows = False  # curved arrows between flow cards
    card_radius = 22.0
    stroke_w = 2.0
    fx_pad = 0

    def __init__(self, book: Any, width: int, height: int):
        super().__init__(book, width, height)
        if self.glow is not None or self.shadow is not None:
            self.fx_pad = int(round(16 * self.k))

    def canvas(self, w: int, h: int) -> Image.Image:  # type: ignore[override]
        return canvas(self.name, w, h)

    def option_style(self, v: int) -> OptionStyle:
        st = super().option_style(v)
        if v == 3 and self.strike is not None:
            return OptionStyle(text=st.text, stroke=st.stroke, fill=st.fill, width=st.width, check=st.check,
                               strike=self.strike)
        return st

    # ---- effects
    def _fx(self, im: Image.Image, box: Any, radius: float, stroke: Any) -> None:
        if self.shadow is not None:
            shapes.shadow(im, box, radius, self.shadow, (0, 5 * self.k), 7 * self.k)
        if self.glow is not None:
            col = stroke if stroke is not None else self.glow
            shapes.glow(im, box, radius, col, 3, 7 * self.k, self.glow_strength)

    def _radius(self, box: Any) -> float:
        return min(self.card_radius * self.k, (box[3] - box[1]) / 2)

    def underline(self, d, x0, x1, y, col, w=6, seed=1):  # type: ignore[override]
        im = _target(d)
        if im is None or not self.chalky:
            return super().underline(d, x0, x1, y, col, w, seed)
        shapes.rough_line(im, (x0, y), (x1, y + 2), self.palette.accent_line, self.underline_w, seed)

    def arrow(self, d, p0, p1, col, w=7, seed=3):  # type: ignore[override]
        im = _target(d)
        if im is None or not (self.curved or self.chalky):
            return super().arrow(d, p0, p1, col, w, seed)
        if self.chalky:
            shapes.rough_line(im, p0, p1, col, 4, seed)
            a = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
            for da in (0.5, -0.5):
                shapes.rough_line(im, p1, (p1[0] - 22 * math.cos(a + da), p1[1] - 22 * math.sin(a + da)), col, 4, seed + 1)
            return None
        mid = ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2 - 22)
        shapes.curve_arrow(im, p0, mid, p1, self.palette.accent_line, 4, 20)
        return None

    def flow_arrow(self, im: Image.Image, p0: Any, ctrl: Any, p1: Any) -> None:
        shapes.curve_arrow(im, p0, ctrl, p1, self.palette.accent_line, 3.5, 16)

    def box(self, d, box, col, w=6, seed=9, fill=None):  # type: ignore[override]
        im = _target(d)
        if im is None:
            return super().box(d, box, col, w, seed, fill)
        r = self._radius(box)
        self._fx(im, box, r, col if self.glow is not None and w >= 3 else None)
        shapes.rrect(im, box, r, fill=fill if fill is not None else self._option_fill(), outline=col, width=min(w, 3))
        return None

    def _option_fill(self) -> Any:
        return self.palette.card_fill if self.shadow is not None or self.glow is not None else None

    def card(self, d, box, col, seed=9, tip=False):  # type: ignore[override]
        im = _target(d)
        if im is None:
            return super().card(d, box, col, seed, tip)
        p = self.palette
        stroke, fill = (p.tip_stroke, p.tip_fill) if tip else (p.card_stroke, p.card_fill)
        r = self._radius(box)
        self._fx(im, box, r, stroke)
        shapes.rrect(im, box, r, fill=fill, outline=stroke, width=self.stroke_w)
        if tip and self.tip_bar is not None:
            bx = box[0] + 10 * self.k
            shapes.rrect(im, (bx, box[1] + 16 * self.k, bx + 7 * self.k, box[3] - 16 * self.k), 3.5 * self.k,
                         fill=self.tip_bar)
        return None

    def ellipse(self, d, box, col, w=6, seed=5):  # type: ignore[override]
        """The hook badge / circled answer: a pill outline with a see-through tint (text underneath stays readable)."""
        im = _target(d)
        if im is None:
            return super().ellipse(d, box, col, w, seed)
        tint = self.palette.tip_fill
        tint = (*tint[:3], min(tint[3] if len(tint) > 3 else 255, 40))
        shapes.rrect(im, box, min((box[3] - box[1]) / 2, 64 * self.k), fill=tint, outline=col, width=2.5)
        return None

    def panel(self, im: Image.Image, box: tuple[float, float, float, float], dividers: list[float]) -> None:
        p = self.palette
        r = 24 * self.k
        self._fx(im, box, r, p.card_stroke)
        shapes.rrect(im, box, r, fill=p.card_fill, outline=p.card_stroke, width=self.stroke_w)
        for y in dividers:
            if self.chalky:
                shapes.rough_line(im, (box[0] + 28, y), (box[2] - 28, y), p.card_stroke, 1.6, int(y), passes=1)
            else:
                shapes.line(im, [(box[0] + 28, y), (box[2] - 28, y)], _soft_col(p.card_stroke), 1.5, round_caps=False)


def _soft_col(c: Any) -> Any:
    return (*c[:3], min(c[3], 150) if len(c) > 3 else 150)


@register_theme
class MasterJi(LookTheme):
    name = "masterji"
    palette = MASTERJI
    vibe = "MasterJi mentor: warm dark, orange key underline, curved arrows"
    best_for = "Worked examples, maths derivations, MCQ elimination"
    underline_key = True
    highlight_underline = H("#F97316")
    underline_w = 7.0
    curved = True
    flow_arrows = True
    tip_bar = H("#F97316")
    strike = (249, 115, 22, 210)


@register_theme
class AmberGlow(LookTheme):
    name = "amber_glow"
    palette = AMBER
    vibe = "(A) Amber neon glow: black-amber canvas, glowing gold outlines"
    best_for = "Exam tricks, maths shortcuts, high-energy hooks"
    glow = H("#F59E0B")
    glow_strength = 0.85
    underline_w = 5.0
    tip_bar = H("#FF8C1A")


@register_theme
class EditorialCream(LookTheme):
    name = "editorial_cream"
    palette = CREAM
    vibe = "(B) Editorial cream: watercolour wash, navy ink, terracotta"
    best_for = "Marathi/English grammar, reading passages, stories"
    underline_w = 5.0
    tip_bar = H("#C8643C")
    stroke_w = 1.6
    chip_dot = H("#FFFFFF")

    def chip_look(self, index: int, kind_chip: bool = False) -> tuple[Any, Any, Any]:
        if kind_chip:
            return H("#C8643C"), H("#C8643C"), H("#FFFFFF")  # terracotta badge
        return (255, 250, 243, 200), self.palette.chip_stroke, self.palette.chip_text


@lru_cache(maxsize=4)
def _workbook_canvas(w: int, h: int) -> Image.Image:
    image = Image.new("RGB", (w, h), "#F8FAFC")
    draw = ImageDraw.Draw(image)
    step = max(16, round(w / 48))
    for x in range(0, w, step):
        draw.line((x, 0, x, h), fill="#E6EDF5")
    for y in range(0, h, step):
        draw.line((0, y, w, y), fill="#E6EDF5")
    return image


@register_theme
class Workbook(LookTheme):
    name = "workbook"
    vibe = "Light grid paper, navy ink, blue accents and yellow highlights"
    best_for = "Illustrated reading comprehension and worked exam examples"
    palette = _pal(
        name, bg=H("#F8FAFC"), head=H("#1E40AF"), body=H("#0F172A"), muted=H("#475569"),
        chip_stroke=H("#CBD5E1"), chip_text=H("#0F172A"), card_fill=H("#FFFFFF"), card_stroke=H("#A6BED7"),
        cream=H("#0F172A"), pill_fill=H("#FDE68A"), green=H("#047857"), track=H("#CBD5E1"), prog=H("#1E40AF"),
        tip_stroke=H("#B45309"), tip_fill=H("#FEF3C7"), accent_line=H("#1E40AF"),
        colours={**CREAM.colours, "black": H("#0F172A"), "blue": H("#1E40AF"), "red": H("#1E40AF"),
                 "green": H("#047857"), "orange": H("#92400E")},
        timer={"fill": H("#FFFFFF"), "outline": H("#1E40AF"), "pie": H("#DBEAFE"), "text": H("#0F172A")},
    )

    def canvas(self, w: int, h: int) -> Image.Image:
        return _workbook_canvas(w, h).copy()


@register_theme
class Classroom(LookTheme):
    """Periwinkle classroom: slides with a heading get a tall indigo banner holding the white heading."""

    name = "classroom"
    palette = CLASSROOM
    vibe = "(C) Playful classroom: periwinkle, indigo banner, pastel pills"
    best_for = "Class 4-5 MSCE / JNVST, young kids"
    shadow = (46, 49, 146, 46)
    underline_key = True  # a [[pill]] in the heading is the accent; no extra rule under it
    card_radius = 28.0
    underline_w = 6.0
    tip_bar = H("#FFD166")
    tall = False

    def __init__(self, book: Any, width: int, height: int, tall: bool | None = None):
        super().__init__(book, width, height)
        if tall is None:
            self.modes = {False: self, True: type(self)(book, width, height, tall=True)}
        else:
            self.tall = tall

    def for_kind(self, kind: str | None, slide: dict[str, Any] | None = None) -> Theme:
        modes = getattr(self, "modes", None)
        if modes is None:
            return self
        has_heading = kind in ("steps", "flow", "recap") or (kind == "text" and bool((slide or {}).get("heading")))
        return modes[has_heading]

    @property
    def heading_ink(self) -> Any:
        return (255, 255, 255) if self.tall else self.palette.head

    def canvas(self, w: int, h: int) -> Image.Image:  # type: ignore[override]
        return canvas(self.name, w, h, "banner" if self.tall else "")

    def thumb_canvas(self, w: int, h: int) -> Image.Image:
        return canvas(self.name, w, h, "plain")  # no banner: the thumbnail chip sits where the banner would

    def underline(self, d, x0, x1, y, col, w=6, seed=1):  # type: ignore[override]
        im = _target(d)
        if im is None or not self.tall:
            return super().underline(d, x0, x1, y, col, w, seed)
        shapes.line(im, [(x0, y), (x1, y)], H("#FFD166"), self.underline_w)
        return None

    def chip_look(self, index: int, kind_chip: bool = False) -> tuple[Any, Any, Any]:
        if kind_chip:
            return PASTELS[2], PASTELS[2], H("#1E1F4B")
        c = PASTELS[index % len(PASTELS)] if index else (255, 255, 255, 40)
        return c, c if index else self.palette.chip_stroke, H("#1E1F4B") if index else H("#FFFFFF")

    def option_style(self, v: int) -> OptionStyle:
        p = self.palette
        if v == 1:
            return OptionStyle(text=p.head, stroke=H("#7DD3FC"), fill=(224, 244, 255, 255), width=3)
        if v == 2:
            return OptionStyle(text=H("#065F46"), stroke=H("#34D399"), fill=(214, 250, 233, 255), width=3, check=p.green)
        if v == 3:
            return OptionStyle(text=p.muted, stroke=p.card_stroke, fill=(255, 255, 255, 200), width=2)
        return OptionStyle(text=p.head, stroke=p.card_stroke, fill=(255, 255, 255, 255), width=2)


@register_theme
class NeonBlue(LookTheme):
    name = "neon_blue"
    palette = NEON
    vibe = "(D) Electric cyber blue: navy canvas, glowing cyan neon frames"
    best_for = "Balvaidnyanik science, mental ability, tech topics"
    glow = H("#00D4FF")
    glow_strength = 0.95
    underline_w = 5.0
    tip_bar = H("#00D4FF")

    def chip_look(self, index: int, kind_chip: bool = False) -> tuple[Any, Any, Any]:
        return (0, 212, 255, 18), self.palette.chip_stroke, self.palette.chip_text


@register_theme
class Chalkboard(LookTheme):
    name = "chalkboard"
    palette = CHALK
    vibe = "(E) Classic green chalkboard: chalk text, double chalk frame"
    best_for = "Maths and grammar, timeless classroom feel"
    chalky = True
    underline_w = 5.0
    strike = (247, 167, 160, 200)
    card_radius = 10.0
    stroke_w = 1.8


@register_theme
class GlassPurple(LookTheme):
    name = "glass_purple"
    palette = GLASS
    vibe = "(F) Frosted purple glass: gradient waves, translucent cards"
    best_for = "Class 8-10, modern / tech topics"
    underline_w = 5.0
    tip_bar = H("#FF6B9D")
    card_radius = 26.0
    shadow = (20, 6, 40, 70)

    def chip_look(self, index: int, kind_chip: bool = False) -> tuple[Any, Any, Any]:
        if kind_chip:
            return (255, 107, 157, 60), H("#FF6B9D"), H("#FFFFFF")
        return (255, 255, 255, 26), self.palette.chip_stroke, self.palette.chip_text


LOOKS = (MasterJi, AmberGlow, EditorialCream, Classroom, NeonBlue, Chalkboard, GlassPurple)

__all__ = ["LOOKS", "PALETTES", "LookTheme", "canvas", "canvas_cache_info"]
