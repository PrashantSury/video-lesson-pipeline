"""Contact sheets for human inspection, kept separate from lesson assets."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageOps

from vlp.config import Series
from vlp.figures import figures
from vlp.figures.crop import encode
from vlp.figures.verification import inspect
from vlp.lessons.lesson import LessonError
from vlp.render.text import FontBook, RenderReport, wrap
from vlp.util import atomic_write_bytes


def overlay(image: Image.Image, lines: list[dict[str, Any]], book: FontBook) -> Image.Image:
    """Keep labels outside the thumbnail so the first glyph is always visible."""
    margin = 36
    result = ImageOps.expand(image, border=(margin, 0, 0, 0), fill="#f2f6fa")
    draw = ImageDraw.Draw(result)
    for n, line in enumerate(lines, 1):
        x, y, r, b = [round(v * s) for v, s in zip(line["box"], image.size * 2, strict=True)]
        draw.rectangle((margin + x, y, margin + r, b), outline="#cc4400", width=1)
        center = max(9, min(result.height - 10, (y + b) // 2))
        draw.rectangle((0, center - 9, margin - 5, center + 9), fill="#9b3300")
        book.get(14).draw(result, ((margin - 5) / 2, center), str(n), "white", "mm")
    return result


def preview(series: Series, episode: str, *, lines: bool, dry_run: bool) -> RenderReport:
    lesson = series.lesson_path(episode)
    items = figures.proposals(lesson, series.sources_root)
    book = FontBook(series.style(), "cards")
    if not items:
        print("No figure directives")
        return book.report
    rows = []
    height = 68
    font = book.get(20, False)
    for d in items:
        evidence = inspect(lesson, series.sources_root, d)
        png: Path | None = evidence.png
        state = evidence.state
        info = evidence.info
        verification = evidence.verification
        source = Path(d["source"].replace(chr(92), "/")).name
        source_type = d.get("type", "pdf")
        location = f"PDF page {d['page']}" if source_type == "pdf" else "image source"
        labels = [
            f"{d['id']}   /   slide {d['slide']}",
            f"{source}   /   {location}   /   {d['purpose']}",
            f"{state}   /   {verification}",
        ]
        for warning in info["warnings"] if isinstance(info.get("warnings"), list) else []:
            labels.append(f"Warning: {warning}")
        if png is not None and png.is_file():
            try:
                with Image.open(png) as original:
                    original.verify()
            except (OSError, SyntaxError, ValueError):
                labels.append("Unreadable image")
                png = None
        text = [s for label in labels for s in wrap(font, label, 690)]
        size = max(296, 54 + len(text) * 34)
        rows.append((png, text, height, size, info.get("lines", []) if state == "cropped" else []))
        height += size
    if height * 1280 > 80_000_000:
        raise LessonError("Too many figures for one preview, reduce the episode size")
    for numbered in [False, True] if lines else [False]:
        dest = figures.safe_path(
            series.project.output_dir, f"{series.name}/{episode}/figures-" + ("lines.png" if numbered else "contact-sheet.png")
        )
        print("DRY RUN: would write" if dry_run else "Preview:", dest)
        if dry_run:
            continue
        canvas = Image.new("RGB", (1280, height), "#132f45")
        draw = ImageDraw.Draw(canvas)
        book.get(26).draw(
            canvas, (28, 32), f"{episode}  /  {'Line positions' if numbered else 'Proposed figures'}", "white", "lm"
        )
        for png, text, top, size, boxes in rows:
            draw.rectangle((0, top, 1279, top + size - 2), fill="#f2f6fa")
            if png and png.is_file():
                with Image.open(png) as original:
                    original.thumbnail((464 if numbered else 500, 260))
                    thumb = original.convert("RGB")
                if numbered:
                    thumb = overlay(thumb, boxes, book)
                canvas.paste(thumb, (270 - thumb.width // 2, top + (size - thumb.height) // 2))
            else:
                font.draw(canvas, (270, top + size // 2), "No preview", "#486177", "mm")
            for j, label in enumerate(text):
                face = book.get(20, j == 0)
                while face.length(label) > 700 and face.size > 10:
                    face = book.get(face.size - 1, j == 0)
                face.draw(canvas, (550, top + 36 + j * 34), label, "#953b11" if label.startswith("Warning") else "#132f45", "lm")
        atomic_write_bytes(dest, encode(canvas, 100))
    if book.report.missing_glyphs:
        raise LessonError(f"Missing preview glyphs: {list(book.report.missing_glyphs)}")
    return book.report
