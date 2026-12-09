"""1280x720 thumbnail in the episode's theme. Saved as PNG, or JPEG if the PNG exceeds 2 MB."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from vlp.render.text import FontBook, RenderReport, draw_markup, fit
from vlp.render.theme import make_theme, paste_logo

MAX_BYTES = 2 * 1024 * 1024


def render_thumbnail(lesson_data: dict[str, Any], style: dict[str, Any], theme_name: str, out: Path,
                     logo: Path | None = None, report: RenderReport | None = None) -> Path:
    W, H = 1280, 720
    book = FontBook(style, theme_name, report)
    theme = make_theme(theme_name, book, W, H)
    th = lesson_data.get("thumb", {})
    im = Image.new("RGB", (W, H), theme.board)
    d = ImageDraw.Draw(im)
    theme.box(d, (18, 18, W - 18, H - 18), theme.muted, 8, 2)
    book.report.context = "thumbnail"
    main = th.get("primary") or lesson_data.get("title", "")
    font, lines, lh = fit(book, main, 820, 300, 130, where="thumbnail primary")
    y = 150
    for line in lines[:2]:
        wd = draw_markup(im, font, 60, y, line, theme.colour("blue"))
        y += lh
    theme.underline(d, 60, 60 + min(820, wd), y - lh / 2 + 10, theme.colour("red"), 8, 3)
    if th.get("secondary"):
        f2, l2, _ = fit(book, th["secondary"], 820, 110, 70, where="thumbnail secondary")
        draw_markup(im, f2, 60, y + 60, l2[0], theme.colour("green"))
    if th.get("badge"):
        f3, l3, _ = fit(book, th["badge"], 760, 70, 50, where="thumbnail badge")
        bw = f3.length(l3[0]) + 60
        theme.box(d, (50, 560, 50 + bw, 650), theme.colour("red"), 6, 7, fill=(255, 235, 235))
        draw_markup(im, f3, 80, 605, l3[0], theme.colour("red"))
    if logo:
        paste_logo(im, logo, (900, 230), 330)
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, optimize=True)
    if out.stat().st_size > MAX_BYTES:
        jpg = out.with_suffix(".jpg")
        im.save(jpg, quality=90, optimize=True)
        out.unlink()
        return jpg
    return out
