"""Text drawing with complex-script shaping, glyph coverage checks and fallbacks.

Backends (chosen by style.text.backend = auto | raqm | harfbuzz):
* raqm      Pillow with libraqm. Bundled in Linux/macOS wheels. On Windows it needs fribidi.dll.
* harfbuzz  uharfbuzz + freetype-py. Pure pip wheels on Windows, macOS and Linux, no DLL hunting.
`auto` uses raqm when Pillow reports it, otherwise harfbuzz. Basic (unshaped) layout is never used,
because it breaks Devanagari conjuncts and matras.

Every character is checked against the font chain (primary, then fallbacks). Symbols no font
covers (★ ✓ ✅ ✗ ⏱ → …) are drawn as vector shapes; anything else is substituted or reported as
missing so QA fails instead of showing an empty box.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, features

from vlp.config import font_path
from vlp.render import shapes

# Characters that must stay in the same run as the previous character (marks, joiners, virama).
_JOINERS = {"\u200c", "\u200d", "\u094d"}
# Unicode Script values that carry no script of their own: Common (spaces, ASCII punctuation, ASCII
# digits), Inherited (combining marks, ZWNJ/ZWJ) and Unknown.
_NEUTRAL_SCRIPTS = frozenset({"Zyyy", "Zinh", "Zzzz"})
SUBSTITUTES = {"\u2192\ufe0f": "→", "\u2705": "✓", "\u2714": "✓", "\u2716": "✗", "\u274c": "✗",
               "\u2b50": "★", "\u23f1\ufe0f": "⏱", "\ufe0f": ""}
DRAWN = {"★", "☆", "✓", "✗", "⏱", "→", "←", "•"}
MARKUP = re.compile(r"(\[\[.*?\]\]|\{\{.*?\}\})")


class TextOverflow(ValueError):
    pass


class ShapingUnavailable(RuntimeError):
    pass


@dataclass
class RenderReport:
    """Collected while rendering; QA fails on missing glyphs or overflow."""

    missing_glyphs: dict[str, list[str]] = field(default_factory=dict)
    drawn_symbols: dict[str, int] = field(default_factory=dict)
    fallback_font_chars: dict[str, str] = field(default_factory=dict)
    overflow: list[dict[str, Any]] = field(default_factory=list)
    context: str = ""

    def to_json(self) -> dict[str, Any]:
        return {"missing_glyphs": self.missing_glyphs, "drawn_symbols": self.drawn_symbols,
                "fallback_font_chars": self.fallback_font_chars, "overflow": self.overflow}


@lru_cache(maxsize=64)
def _cmap(path: str) -> frozenset[int]:
    from fontTools.ttLib import TTFont

    with TTFont(path, lazy=True) as font:
        return frozenset(font.getBestCmap().keys())


def select_backend(name: str = "auto") -> str:
    if name in ("auto", "raqm") and features.check("raqm"):
        return "raqm"
    if name == "raqm":
        raise ShapingUnavailable("Pillow has no libraqm (on Windows: fribidi.dll missing). Use backend: harfbuzz.")
    try:
        import freetype  # noqa: F401
        import uharfbuzz  # noqa: F401
    except ImportError as exc:
        raise ShapingUnavailable(
            "No text shaping available. Run `pip install uharfbuzz freetype-py` (included in vlp's "
            "dependencies) or install libraqm/fribidi for Pillow."
        ) from exc
    return "harfbuzz"


def script_runs(text: str) -> list[str]:
    """Split text into runs of one Unicode script (HarfBuzz itemisation, simplified).

    Neutral characters (Common / Inherited / Unknown: spaces, punctuation, ASCII digits, joiners)
    stay with the current run, so leading "(" in "(भित्रा)" or trailing ")" in "भित्रा)" never start
    a new run. A new run starts only when a character of a different strong script appears, e.g.
    "Coward (" | "भित्रा)". Uses the Unicode Script property from fontTools (already a dependency).
    """
    from fontTools.unicodedata import script

    runs: list[str] = []
    current: list[str] = []
    current_script: str | None = None
    for ch in text:
        sc = script(ch)
        if sc not in _NEUTRAL_SCRIPTS:
            if current_script is not None and sc != current_script:
                runs.append("".join(current))
                current = []
            current_script = sc
        current.append(ch)
    if current:
        runs.append("".join(current))
    return runs


class _HBFont:
    """One font file at one size, shaped by HarfBuzz and rasterised by FreeType."""

    def __init__(self, path: str, size: int):
        import freetype
        import uharfbuzz as hb

        self.size = size
        blob = hb.Blob.from_file_path(path)
        self.hb_font = hb.Font(hb.Face(blob))
        self.hb_font.scale = (size * 64, size * 64)
        self.face = freetype.Face(path)
        self.face.set_char_size(size * 64)
        metrics = self.face.size
        self.ascent = metrics.ascender / 64
        self.descent = -metrics.descender / 64

    def shape(self, text: str) -> tuple[list[Any], list[Any]]:
        import uharfbuzz as hb

        infos: list[Any] = []
        positions: list[Any] = []
        # HarfBuzz shapes one script per buffer: guess_segment_properties() takes the first strong
        # script, so "Coward (भित्रा)" would be shaped as Latin and the Devanagari matra reordering
        # and conjuncts would be skipped. Shape each script run separately (same runs for
        # length() and draw(), which both go through here).
        for run in script_runs(text):
            buf = hb.Buffer()
            buf.add_str(run)
            buf.guess_segment_properties()
            hb.shape(self.hb_font, buf, {"kern": True, "liga": True})
            infos.extend(buf.glyph_infos)
            positions.extend(buf.glyph_positions)
        return infos, positions

    def length(self, text: str) -> float:
        _, positions = self.shape(text)
        return sum(p.x_advance for p in positions) / 64

    def draw(self, image: Image.Image, x: float, baseline: float, text: str, fill: Any) -> None:
        import freetype

        infos, positions = self.shape(text)
        pad = int(self.size)
        width = int(math.ceil(sum(p.x_advance for p in positions) / 64)) + 2 * pad
        height = int(math.ceil(self.ascent + self.descent)) + 2 * pad
        ox, oy = int(math.floor(x)) - pad, int(math.floor(baseline - self.ascent)) - pad
        mask = Image.new("L", (max(1, width), max(1, height)), 0)
        pen = x - ox
        base = baseline - oy
        for info, pos in zip(infos, positions, strict=True):
            self.face.load_glyph(info.codepoint, freetype.FT_LOAD_DEFAULT | freetype.FT_LOAD_NO_BITMAP)
            self.face.glyph.render(freetype.FT_RENDER_MODE_NORMAL)
            bmp = self.face.glyph.bitmap
            if bmp.width and bmp.rows:
                glyph = Image.frombuffer("L", (bmp.width, bmp.rows), bytes(bmp.buffer), "raw", "L", bmp.pitch, 1)
                gx = int(round(pen + pos.x_offset / 64 + self.face.glyph.bitmap_left))
                gy = int(round(base - pos.y_offset / 64 - self.face.glyph.bitmap_top))
                region = mask.crop((gx, gy, gx + bmp.width, gy + bmp.rows))
                mask.paste(Image.composite(glyph, region, glyph), (gx, gy))
            pen += pos.x_advance / 64
        tile = Image.new(image.mode, mask.size, fill)
        image.paste(tile, (ox, oy), mask)


class Font:
    """A font chain at one size: primary file plus fallbacks, one shaping backend."""

    def __init__(self, files: list[str], size: int, backend: str, report: RenderReport | None = None):
        self.files = files
        self.size = size
        self.backend = backend
        self.report = report
        self._faces: dict[str, Any] = {}

    def _face(self, path: str) -> Any:
        if path not in self._faces:
            if self.backend == "raqm":
                self._faces[path] = ImageFont.truetype(path, self.size, layout_engine=ImageFont.Layout.RAQM)
            else:
                self._faces[path] = _HBFont(path, self.size)
        return self._faces[path]

    @property
    def metrics(self) -> tuple[float, float]:
        face = self._face(self.files[0])
        if self.backend == "raqm":
            asc, desc = face.getmetrics()
            return float(asc), float(desc)
        return face.ascent, face.descent

    # ---- run segmentation
    def runs(self, text: str) -> list[tuple[str, str]]:
        """Split into (font_path | 'drawn:<ch>' | 'missing', text) runs."""
        for src, dst in SUBSTITUTES.items():
            text = text.replace(src, dst)
        runs: list[tuple[str, str]] = []
        for ch in text:
            target = self._target(ch)
            if runs and (unicodedata.category(ch).startswith("M") or ch in _JOINERS or
                         (runs[-1][1] and runs[-1][1][-1] in _JOINERS)) and not runs[-1][0].startswith("drawn"):
                runs[-1] = (runs[-1][0], runs[-1][1] + ch)
                continue
            if runs and runs[-1][0] == target and not target.startswith("drawn"):
                runs[-1] = (target, runs[-1][1] + ch)
            else:
                runs.append((target, ch))
        return runs

    def _target(self, ch: str) -> str:
        if ch.isspace():
            return self.files[0]
        code = ord(ch)
        for i, path in enumerate(self.files):
            if code in _cmap(path):
                if i and self.report is not None:
                    self.report.fallback_font_chars[ch] = Path(path).name
                return path
        if ch in DRAWN:
            return f"drawn:{ch}"
        return "missing"

    def length(self, text: str) -> float:
        total = 0.0
        for target, run in self.runs(text):
            if target.startswith("drawn"):
                total += self.size * 0.95
            else:
                face = self._face(self.files[0] if target == "missing" else target)
                total += face.getlength(run) if self.backend == "raqm" else face.length(run)
        return total

    def draw(self, image: Image.Image, xy: tuple[float, float], text: str, fill: Any,
             anchor: str = "ls") -> float:
        """Draw at xy. anchor: 'ls' baseline-left, 'lm' middle-left, 'mm' centre, 'la' top-left."""
        asc, desc = self.metrics
        width = self.length(text)
        x, y = xy
        if anchor[0] == "m":
            x -= width / 2
        baseline = {"s": y, "m": y + (asc - desc) / 2, "a": y + asc}[anchor[1]]
        draw = ImageDraw.Draw(image)
        for target, run in self.runs(text):
            if target.startswith("drawn"):
                draw_symbol(draw, run, x, baseline, self.size, fill)
                if self.report is not None:
                    self.report.drawn_symbols[run] = self.report.drawn_symbols.get(run, 0) + 1
                x += self.size * 0.95
                continue
            if target == "missing":
                if self.report is not None:
                    self.report.missing_glyphs.setdefault(run, []).append(self.report.context)
                target = self.files[0]
            face = self._face(target)
            if self.backend == "raqm":
                draw.text((x, baseline), run, font=face, fill=fill, anchor="ls")
                x += face.getlength(run)
            else:
                face.draw(image, x, baseline, run, fill)
                x += face.length(run)
        return width


def draw_symbol(draw: ImageDraw.ImageDraw, ch: str, x: float, baseline: float, size: int, fill: Any) -> None:
    """Vector stand-ins for symbols the bundled fonts don't cover."""
    s = size * 0.8
    cx, cy = x + size * 0.47, baseline - size * 0.35
    w = max(3, size // 12)
    if ch in "★☆":
        pts = []
        for k in range(10):
            r = s * (0.5 if k % 2 == 0 else 0.21)
            a = -math.pi / 2 + k * math.pi / 5
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        if ch == "★":
            draw.polygon(pts, fill=fill)
        else:
            draw.polygon(pts, outline=fill, width=w)
    elif ch == "✓":
        draw.line([(cx - s * .38, cy), (cx - s * .1, cy + s * .3), (cx + s * .42, cy - s * .35)], fill=fill, width=w + 2,
                  joint="curve")
    elif ch == "✗":
        r = s * 0.35
        draw.line([(cx - r, cy - r), (cx + r, cy + r)], fill=fill, width=w + 2)
        draw.line([(cx - r, cy + r), (cx + r, cy - r)], fill=fill, width=w + 2)
    elif ch == "⏱":
        r = s * 0.42
        draw.ellipse([cx - r, cy - r + s * .06, cx + r, cy + r + s * .06], outline=fill, width=w)
        draw.line([(cx, cy + s * .06), (cx, cy - r * .55)], fill=fill, width=w)
        draw.line([(cx - r * .3, cy - r - s * .04), (cx + r * .3, cy - r - s * .04)], fill=fill, width=w)
    elif ch in "→←":
        d = 1 if ch == "→" else -1
        x0, x1 = cx - d * s * .42, cx + d * s * .42
        draw.line([(x0, cy), (x1, cy)], fill=fill, width=w)
        draw.line([(x1, cy), (x1 - d * s * .22, cy - s * .2)], fill=fill, width=w)
        draw.line([(x1, cy), (x1 - d * s * .22, cy + s * .2)], fill=fill, width=w)
    elif ch == "•":
        r = s * 0.12
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill)


class FontBook:
    """Creates Font chains for a theme and records glyph/overflow problems in one report."""

    def __init__(self, style: dict[str, Any], theme: str, report: RenderReport | None = None):
        fonts = style["fonts"]
        family = fonts.get(theme)
        if not family:
            # Share a parent's fonts without changing the style hash of existing lessons.
            from vlp.render.theme import THEMES

            parent = getattr(THEMES.get(theme), "font_theme", "cards")
            family = fonts.get(parent) or fonts["cards"]
        self.regular = str(font_path(family["regular"]))
        self.bold = str(font_path(family["bold"]))
        self.fallbacks = [str(font_path(f)) for f in fonts.get("fallbacks", [])]
        for path in [self.regular, self.bold, *self.fallbacks]:
            if not Path(path).is_file():
                raise FileNotFoundError(f"font not found: {path}")
        self.backend = select_backend(style.get("text", {}).get("backend", "auto"))
        self.report = report if report is not None else RenderReport()
        self.min_size = int(style.get("text", {}).get("min_size", 26))
        self._cache: dict[tuple[int, bool], Font] = {}

    def get(self, size: int, bold: bool = True) -> Font:
        key = (int(size), bold)
        if key not in self._cache:
            primary = self.bold if bold else self.regular
            self._cache[key] = Font([primary, *self.fallbacks], int(size), self.backend, self.report)
        return self._cache[key]

    def missing_in(self, text: str) -> list[str]:
        """Characters no font covers and no drawn symbol exists for (used by lesson checks)."""
        font = self.get(40)
        return sorted({run for target, run in font.runs(text) if target == "missing"})


# ---- markup and fitting
def plain(text: str) -> str:
    return re.sub(r"\[\[(.*?)\]\]|\{\{(.*?)\}\}", lambda m: m.group(1) or m.group(2) or "", text)


def markup_width(font: Font, text: str) -> float:
    return font.length(plain(text))


def draw_markup(image: Image.Image, font: Font, x: float, y: float, text: str, colour: Any, *,
                centre: bool = False, highlight: Any = (255, 236, 120), accent: Any = (206, 34, 46),
                highlight_ink: Any = None, smooth: bool = False, highlight_underline: Any = None) -> float:
    """[[x]] = highlighted, {{x}} = accent colour. y is the vertical middle. Returns width.

    `highlight` is the pill behind [[x]] (None = no pill), `highlight_ink` the text colour inside it (default:
    the normal colour). `smooth` anti-aliases the pill. `highlight_underline` (a colour) also draws a bold
    MasterJi-style bar under each [[x]]."""
    parts = [p for p in MARKUP.split(text) if p]
    widths = [font.length(p[2:-2] if p[:2] in ("[[", "{{") else p) for p in parts]
    total = sum(widths)
    cx = x - total / 2 if centre else x
    draw = ImageDraw.Draw(image)
    for part, width in zip(parts, widths, strict=True):
        if part.startswith("[["):
            if highlight is not None:
                box = (cx - 6, y - font.size * .55, cx + width + 6, y + font.size * .62)
                if smooth:
                    shapes.rrect(image, box, 10, fill=highlight)
                else:
                    draw.rounded_rectangle(box, 10, fill=highlight)
            font.draw(image, (cx, y), part[2:-2], highlight_ink if highlight_ink is not None else colour, "lm")
            if highlight_underline is not None:
                uy = y + font.size * .62
                shapes.line(image, [(cx + 2, uy), (cx + width - 2, uy)], highlight_underline, max(3.0, font.size * .07))
        elif part.startswith("{{"):
            font.draw(image, (cx, y), part[2:-2], accent, "lm")
        else:
            font.draw(image, (cx, y), part, colour, "lm")
        cx += width
    return total


_DISPLAY_DEV_SPLIT_DUP = re.compile(r"([\u0901-\u0903\u093e-\u094d\u0962\u0963])\s+\1(?=[\u0900-\u097f])")
_DISPLAY_DEV_SPLIT_SIGN = re.compile(r"(?<=[\u0900-\u097f])\s+([\u0901-\u0903\u093e-\u094d\u0962\u0963])(?=[\u0900-\u097f])")


def sanitize_display_text(text: str) -> str:
    """Repair stray whitespace before Devanagari combining marks so matras never detach."""
    if not text:
        return text
    out = _DISPLAY_DEV_SPLIT_DUP.sub(r"\1", text)
    out = _DISPLAY_DEV_SPLIT_SIGN.sub(r"\1", out)
    return out


def wrap(font: Font, text: str, max_width: float) -> list[str]:
    text = sanitize_display_text(text)
    lines: list[str] = []
    for paragraph in text.split("\n"):
        raw_words = paragraph.split(" ")
        # Never allow a token starting with a combining mark (e.g. stray Devanagari matra) to split from its base.
        words: list[str] = []
        for token in raw_words:
            if words and token and unicodedata.category(token[0]).startswith("M"):
                words[-1] = words[-1] + token
            else:
                words.append(token)
        line = ""
        for word in words:
            candidate = f"{line} {word}" if line else word
            if line and markup_width(font, candidate) > max_width:
                lines.append(line)
                line = word
            else:
                line = candidate
        lines.append(line)
    return lines


def fit(book: FontBook, text: str, max_width: float, max_height: float, size: int, *, bold: bool = True,
        line_gap: float = 1.3, max_lines: int | None = None, where: str = "") -> tuple[Font, list[str], float]:
    """Largest size (down to style.text.min_size) where wrapped text fits. Records overflow if none does."""
    current = size
    while True:
        font = book.get(current, bold)
        lines = wrap(font, text, max_width)
        height = len(lines) * current * line_gap
        widest = max((markup_width(font, ln) for ln in lines), default=0)
        if widest <= max_width and height <= max_height and (max_lines is None or len(lines) <= max_lines):
            return font, lines, current * line_gap
        if current <= book.min_size:
            book.report.overflow.append({"where": where or book.report.context, "text": plain(text)[:80],
                                         "needed": [round(widest), round(height)],
                                         "box": [round(max_width), round(max_height)],
                                         **({"lines": len(lines), "max_lines": max_lines} if max_lines is not None else {})})
            return font, lines, current * line_gap
        current = max(book.min_size, current - 2)
