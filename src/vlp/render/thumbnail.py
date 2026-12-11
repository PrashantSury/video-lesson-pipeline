"""1280x720 thumbnail in the episode's theme. Saved as PNG, or JPEG if the PNG exceeds 2 MB."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from vlp.render import shapes
from vlp.render.chai import ChaiTheme
from vlp.render.text import FontBook, RenderReport, draw_markup, fit
from vlp.render.theme import HEADER_SEP, make_theme, paste_logo

MAX_BYTES = 2 * 1024 * 1024


def _finish(im: Image.Image, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, optimize=True)
    if out.stat().st_size > MAX_BYTES:
        jpg = out.with_suffix(".jpg")
        im.save(jpg, quality=90, optimize=True)
        out.unlink()
        return jpg
    return out


def _chai_thumbnail(lesson_data: dict[str, Any], th: dict[str, Any], book: FontBook, theme: ChaiTheme, out: Path,
                    logo: Path | None, report: RenderReport | None) -> Path:
    """ChaiCode look for YouTube: big white Mukta headline with a cream highlight, hairline chip and pill, no clutter."""
    W, H = 1280, 720
    p = theme.palette
    im = theme.thumb_canvas(W, H).copy()
    book.report.context = "thumbnail"
    header = lesson_data.get("header", {})
    chip_text = (header.get("primary") or "").split(HEADER_SEP)[0]
    if chip_text:
        f = book.get(30, False)
        chip_text = chip_text if f.length(chip_text) < 760 else chip_text[:30].rstrip() + "..."
        cw = f.length(chip_text) + 56
        shapes.rrect(im, (64, 56, 64 + cw, 112), 28, outline=p.chip_stroke, width=2)
        f.draw(im, (64 + 28, 84), chip_text, p.chip_text, "lm")
    text_w = 800 if logo else 1100
    main = th.get("primary") or lesson_data.get("title", "")
    font, lines, lh = fit(book, main, text_w, 330, 140, max_lines=2, where="thumbnail primary")
    y = 230
    wd = 0.0
    for line in lines[:2]:
        wd = max(wd, draw_markup(im, font, 64, y, line, p.head, **theme.mark()))
        y += lh
    base = y - lh / 2 + 14
    shapes.line(im, [(64, base), (64 + min(text_w, max(wd, 160)) * 0.45, base)], p.cream, 8)
    if th.get("secondary"):
        f2, l2, _ = fit(book, th["secondary"], text_w, 110, 72, bold=False, max_lines=1, where="thumbnail secondary")
        draw_markup(im, f2, 64, base + 70, l2[0], p.body, **theme.mark())
    if th.get("badge"):
        f3, l3, _ = fit(book, th["badge"], 760, 70, 50, max_lines=1, where="thumbnail badge")
        bw = f3.length(l3[0]) + 72
        shapes.rrect(im, (64, 566, 64 + bw, 650), 42, fill=p.tip_fill, outline=p.cream, width=2.5)
        draw_markup(im, f3, 64 + 36, 608, l3[0], p.cream, **theme.mark())
    if logo:
        size = 330
        shapes.circle(im, 900 + size / 2, 360, size / 2 + 14, outline=p.tip_stroke, width=3)
        paste_logo(im, logo, (900, 360 - size // 2), size)
    return _finish(im, out)


def render_thumbnail(lesson_data: dict[str, Any], style: dict[str, Any], theme_name: str, out: Path,
                     logo: Path | None = None, report: RenderReport | None = None) -> Path:
    W, H = 1280, 720
    book = FontBook(style, theme_name, report)
    theme = make_theme(theme_name, book, W, H)
    th = lesson_data.get("thumb", {})
    chai = theme.for_kind("hook", None)  # chai_hybrid thumbnails always use the high-contrast ChaiCode Dark look
    if isinstance(chai, ChaiTheme):
        return _chai_thumbnail(lesson_data, th, book, chai, out, logo, report)
    im = Image.new("RGB", (W, H), theme.board)
    d = ImageDraw.Draw(im)
    theme.box(d, (18, 18, W - 18, H - 18), theme.muted, 8, 2)
    book.report.context = "thumbnail"
    main = th.get("primary") or lesson_data.get("title", "")
    font, lines, lh = fit(book, main, 820, 300, 130, max_lines=2, where="thumbnail primary")
    y = 150
    for line in lines[:2]:
        wd = draw_markup(im, font, 60, y, line, theme.colour("blue"))
        y += lh
    theme.underline(d, 60, 60 + min(820, wd), y - lh / 2 + 10, theme.colour("red"), 8, 3)
    if th.get("secondary"):
        f2, l2, _ = fit(book, th["secondary"], 820, 110, 70, max_lines=1, where="thumbnail secondary")
        draw_markup(im, f2, 60, y + 60, l2[0], theme.colour("green"))
    if th.get("badge"):
        f3, l3, _ = fit(book, th["badge"], 760, 70, 50, max_lines=1, where="thumbnail badge")
        bw = f3.length(l3[0]) + 60
        theme.box(d, (50, 560, 50 + bw, 650), theme.colour("red"), 6, 7, fill=(255, 235, 235))
        draw_markup(im, f3, 80, 605, l3[0], theme.colour("red"))
    if logo:
        paste_logo(im, logo, (900, 230), 330)
    return _finish(im, out)
