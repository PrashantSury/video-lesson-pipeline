"""Tiny synthetic textbooks for tests. Never use real (copyrighted) books in tests."""

from __future__ import annotations

from pathlib import Path

import pymupdf

FONT = Path(__file__).resolve().parents[1] / "src/vlp/assets/fonts/NotoSansDevanagari-Regular.ttf"
DIGITS = "०१२३४५६७८९"

CHAPTERS = [
    (1, "पहिला धडा", 1),
    (2, "पावसाची गंमत (कविता)", 3),
    (3, "कौतुकाची थाप", 5),
]


def dev(number: int) -> str:
    return "".join(DIGITS[int(d)] for d in str(number))


def put(page, xy, text, size=11):
    page.insert_text(xy, text, fontfile=str(FONT), fontname="deva", fontsize=size)


def make_book(path: Path, *, garble: bool = False, contents: bool = True, body: dict[int, list[str]] | None = None,
              chapters=CHAPTERS) -> Path:
    """Cover, contents page, then printed pages 1..8 (PDF page = printed + 2). Garbled text doubles vowel signs."""
    def g(text: str) -> str:
        return text.replace("ा", "ाा").replace("ु", "ुु") if garble else text

    doc = pymupdf.open()
    put(doc.new_page(), (60, 80), "मराठी पुस्तक", 20)
    toc = doc.new_page()
    if contents:
        put(toc, (220, 60), g("अनुक्रमणिका"), 16)
        y = 110
        for number, title, page in chapters:
            put(toc, (80, y), dev(number) + ".")
            put(toc, (110, y), g(title))
            put(toc, (300, y), dev(page))
            put(toc, (110, y + 18), "- लेखक नाव")
            y += 44
    starts = {page: (number, title) for number, title, page in chapters}
    for printed in range(1, 9):
        page = doc.new_page()
        if printed in starts:
            number, title = starts[printed]
            put(page, (80, 70), g(f"{dev(number)}. {title}"), 16)
        for i, line in enumerate((body or {}).get(printed, [])):
            put(page, (60, 110 + 18 * i), g(line))
        put(page, (290, 800), str(printed), 9)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
    doc.close()
    return path
