"""Line coordinates use displayed PDF points, including page rotation."""

from __future__ import annotations

import csv
import io
import re
import subprocess
import unicodedata
from dataclasses import dataclass
from typing import Any

from vlp.lessons.lesson import LessonError
from vlp.sources.sources import _DAMAGED


@dataclass
class Line:
    text: str
    rect: Any
    block: int
    font: float | None = None
    confidence: float | None = None


def normalize(text: str) -> str:
    text = text.replace("\u200c", "").replace("\u200d", "")
    return " ".join(unicodedata.normalize("NFC", text).split())


def native(page: Any) -> list[Line]:
    import pymupdf as pdf

    result = []
    for i, block in enumerate(page.get_text("dict", flags=pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES)["blocks"]):
        for line in block.get("lines", []):
            spans = line["spans"]
            text = "".join(s["text"] for s in spans)
            if normalize(text):
                sizes = {s["size"] for s in spans}
                result.append(
                    Line(text, pdf.Rect(line["bbox"]) * page.rotation_matrix, i, sizes.pop() if len(sizes) == 1 else None)
                )
    return result


def parse_tsv(tsv: str, dpi: int) -> list[Line]:
    import pymupdf as pdf

    groups: dict[tuple[int, ...], list[dict[str, str]]] = {}
    reader = csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
    required = {"level", "text", "block_num", "par_num", "line_num", "left", "top", "width", "height", "conf"}
    if not required.issubset(reader.fieldnames or []):
        raise LessonError("Tesseract returned no TSV geometry")
    for row in reader:
        if row["level"] == "5" and row["text"].strip():
            key = tuple(int(row[k]) for k in ("block_num", "par_num", "line_num"))
            groups.setdefault(key, []).append(row)
    result = []
    for key, words in groups.items():
        rect = pdf.Rect()
        scores = []
        for w in words:
            x, y, width, height = (int(w[k]) for k in ("left", "top", "width", "height"))
            rect |= pdf.Rect(x, y, x + width, y + height)
            if float(w["conf"]) >= 0:
                scores.append(float(w["conf"]))
        result.append(
            Line(
                " ".join(w["text"] for w in words),
                rect * (72 / dpi),
                key[0],
                confidence=sum(scores) / len(scores) if scores else None,
            )
        )
    return result


def check_size(width: float, height: float) -> None:
    if min(width, height) <= 0 or max(width, height) > 32000 or width * height > 40_000_000:
        raise LessonError("invalid or excessive raster size (40 MP maximum), reduce dpi or bbox")


def lines_for(page: Any, lang: str | None) -> list[Line]:
    if lang is None:
        return native(page)
    if not re.fullmatch(r"[A-Za-z0-9_]+(?:\+[A-Za-z0-9_]+)*", lang):
        raise LessonError("invalid --ocr-lang, try mar+eng")
    from vlp.sources.textbook import tesseract_command, tesseract_env

    cmd = tesseract_command()
    if not cmd:
        raise LessonError("Install Tesseract and add tesseract to PATH or use --bbox without --ocr-lang")
    env = tesseract_env()
    check_size(page.rect.width * 300 / 72 + 2, page.rect.height * 300 / 72 + 2)
    try:
        langs = subprocess.run([cmd, "--list-langs"], capture_output=True, check=True, timeout=30, env=env)
        if not set(lang.split("+")) <= set(langs.stdout.decode("utf8", "replace").split()):
            raise LessonError(f"Install Tesseract language data for {lang} and check tesseract --list-langs")
        # Tesseract sees the displayed raster already. Do not rotate TSV coordinates again.
        pix = page.get_pixmap(dpi=300)
        out = subprocess.run(
            [cmd, "stdin", "stdout", "-l", lang, "-c", "tessedit_create_tsv=1"],
            input=pix.tobytes("png"),
            capture_output=True,
            check=True,
            timeout=300,
            env=env,
        )
        return parse_tsv(out.stdout.decode("utf8", "replace"), 300)
    except (OSError, subprocess.SubprocessError) as exc:
        raise LessonError(f"Tesseract failed, check {lang} language data or use --bbox") from exc


def matches(lines: list[Line], anchor: str) -> list[tuple[int, int]]:
    needle = normalize(anchor)
    if not needle:
        raise LessonError("empty anchor")
    parts = [normalize(line.text) for line in lines]
    offsets = [i for i, part in enumerate(parts) for _ in range(len(part) + 1)]
    return [(offsets[m.start()], offsets[m.end() - 1]) for m in re.finditer(re.escape(needle), " ".join(parts))]


def extent(lines: list[Line]) -> Any:
    import pymupdf as pdf

    rect = pdf.Rect()
    for line in lines:
        rect |= line.rect
    return rect


def choose(lines: list[Line], anchor: str, occurrence: int | None) -> tuple[int, int]:
    found = matches(lines, anchor)
    if not found or (occurrence and occurrence > len(found)):
        raise LessonError("anchor or occurrence missing (possible legacy font), try --ocr-lang mar+eng or --bbox")
    if len(found) > 1 and occurrence is None:
        choices = "; ".join(f"{i}: {tuple(extent(lines[a : b + 1]))}" for i, (a, b) in enumerate(found, 1))
        raise LessonError("ambiguous anchor, choose --occurrence or --bbox: " + choices)
    return found[(occurrence or 1) - 1]


def select(lines: list[Line], d: dict[str, Any], page: Any) -> list[Line]:
    first, last = choose(lines, d["anchor_from"], d.get("occurrence"))

    # Compare in original text orientation for native rotated pages.
    def horizontal(line: Line) -> Any:
        return line.rect if line.confidence is not None else line.rect * page.derotation_matrix

    start = horizontal(lines[first])
    column = [i for i in range(first, len(lines)) if horizontal(lines[i]).x0 < start.x1 and horizontal(lines[i]).x1 > start.x0]
    if not set(range(first, last + 1)).issubset(column):
        raise LessonError("anchor crosses columns, use --bbox")
    if d.get("anchor_to"):
        tail = [i for i in column if i >= last]
        _, end = choose([lines[i] for i in tail], d["anchor_to"], None)
        last = tail[end]
    elif d.get("figure_layout") != "evidence":
        while last + 1 in column and lines[last + 1].block == lines[first].block:
            last += 1
    selected = [lines[i] for i in column if i <= last]
    box = extent(selected)
    if any((box & line.rect).get_area() > 0.25 * line.rect.get_area() for line in lines if line not in selected):
        raise LessonError("selection overlaps other text, use --bbox")
    return selected


def damaged(lines: list[Line]) -> bool:
    return any(_DAMAGED.search(line.text) or any(unicodedata.category(c) == "Co" for c in line.text) for line in lines)
