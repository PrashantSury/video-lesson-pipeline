"""Read a school textbook PDF by fixed rules: its contents page, chapter pages and clean text. No AI.

Balbharati PDFs carry a broken text layer for Marathi: copied text shows doubled vowel signs (पााठ्यपुुस्तक),
replacement glyphs after the i-sign (नि�र्णय) and doubled consonants after a reph (वर्षष). The damage follows a
small number of fixed patterns, so :func:`repair_text` undoes it. Pages whose text layer is missing or still damaged
after repair are read with Tesseract OCR (Marathi language data ``mar``) when it is installed.
Older books (for example EVS Part 2, Shivchhatrapati) use legacy non-Unicode Devanagari fonts (Shree-Lipi, KrutiDev):
their text layer is ASCII gibberish such as ``{edOÝ‘mnyduMm``. Such pages are recognised by :func:`legacy_encoded`
and read with OCR as well.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

CONTENTS_WORDS = ("अनुक्रमणिका", "अनुक्रमणीका", "अनुक्रम", "contents", "index", "विषयसूची")
_DEV = "\u0900-\u097f"
_SIGNS = "\u0901-\u0903\u093e-\u094c\u0962\u0963"
_DEV_DIGITS = "०१२३४५६७८९"
_TO_ASCII = str.maketrans(_DEV_DIGITS, "0123456789")
_JUNK_AFTER_DEV = re.compile(rf"(?<=[{_DEV}])[\ufffd%0-9\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\xff]+")
_DUP_SIGN = re.compile(rf"([{_SIGNS}\u094d])\1+")
_SPLIT_DUP_SIGN = re.compile(rf"([{_SIGNS}\u094d])[\s\u2000-\u200a\u202f\u205f]+\1(?=[{_DEV}])")
_SPLIT_LEADING_SIGN = re.compile(rf"(?<=[{_DEV}])[\s\u2000-\u200a\u202f\u205f]+([{_SIGNS}\u094d])(?=[{_DEV}])")
_THIN_SPACES = re.compile(r"[\u2000-\u200a\u202f\u205f]")
_BENGALI_TO_DEV_SIGNS = str.maketrans({
    "\u09be": "\u093e",  # া -> ा
    "\u09bf": "\u093f",  # ি -> ि
    "\u09c0": "\u0940",  # ী -> ी
    "\u09c1": "\u0941",  # ু -> ु
    "\u09c2": "\u0942",  # ূ -> ू
    "\u09c7": "\u0947",  # ে -> े
    "\u09cb": "\u094b",  # ো -> ो
})
_HAS_DEV = re.compile(rf"[{_DEV}]")
_DUP_AFTER_REPH = re.compile(r"(र्)([क-ह])\2(?!\u094d)")
_SPLIT_AFTER_ANUSVARA = re.compile(r"([\u093e-\u094c]\u0902) (?=[क-ह])")
_LONE_SIGN = re.compile(rf"(?:(?<=\s)|^)[{_SIGNS}](?=\s|$)", re.M)
_SEMICOLON_IN_WORD = re.compile(r"(?<=\u093f)[;:](?=[\u0900-\u097f])")
# Broken 2026 text layers glue a stray symbol into a word: दि(लेल्या, नि*र्मिती, ठि"काणी.
_JUNK_INSIDE_WORD = re.compile(rf'(?<=[{_DEV}])[(*"#)&](?=[{_DEV}])')
_BAD = re.compile(rf"\ufffd|([{_SIGNS}\u094d])\1|(?:^|\s)[\u093e-\u094d]"
                  rf"|[A-Za-z0-9%\x7f-\xff][{_DEV}]|[{_DEV}][A-Za-z0-9%\x7f-\xff]")
PAGE_NUMBER = re.compile(rf"^[0-9{_DEV_DIGITS}]{{1,3}}$")
_ENTRY_NUMBER = re.compile(rf"^([0-9{_DEV_DIGITS}]{{1,2}})[.)]$")
_BULLETS = {"l", "•", "●", "◆", "■", "*", "o", "▪", "➤"}
WINDOWS_TESSERACT = (r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe")


class TextbookError(ValueError):
    """A plain-language reason a textbook could not be read. Safe to show as is."""


class OcrUnavailable(TextbookError):
    """Tesseract or its language data is not installed."""


def to_int(text: str) -> int:
    return int(text.translate(_TO_ASCII))


# Known recurring Marathi OCR misreads in scanned Balbharati Class 4 textbooks.
OCR_CORRECTIONS: dict[str, str] = {
    "सरावन मईन्यात": "श्रावण महिन्यात",
    "सरावन महिन्यात": "श्रावण महिन्यात",
    "मईन्यात": "महिन्यात",
    "सरावन": "श्रावण",
    "ईजा – विजा": "इजा – विजा",
    "कारजात – काळजात": "काळजात – काळजात",
}


def apply_ocr_corrections(text: str) -> tuple[str, list[dict[str, str]]]:
    """Apply known deterministic OCR phrase fixes and report every correction made."""
    fixes: list[dict[str, str]] = []
    updated = text
    for wrong, right in OCR_CORRECTIONS.items():
        if wrong in updated:
            updated = updated.replace(wrong, right)
            fixes.append({"from": wrong, "to": right})
    return updated, fixes


def repair_text(text: str) -> str:
    """Undo the fixed damage patterns of broken Devanagari text layers. Clean text passes through unchanged."""
    text = unicodedata.normalize("NFC", text).replace("\u200c", "").replace("\u200d", "")
    if _HAS_DEV.search(text):
        text = text.translate(_BENGALI_TO_DEV_SIGNS)
    text = _THIN_SPACES.sub(" ", text)
    text = _JUNK_AFTER_DEV.sub("", text)
    text = _JUNK_INSIDE_WORD.sub("", text)
    text = _SEMICOLON_IN_WORD.sub("", text)
    text = _SPLIT_DUP_SIGN.sub(r"\1", text)
    text = _SPLIT_LEADING_SIGN.sub(r"\1", text)
    text = _DUP_SIGN.sub(r"\1", text)
    text = _DUP_AFTER_REPH.sub(r"\1\2", text)
    text = _SPLIT_AFTER_ANUSVARA.sub(r"\1", text)
    text = _LONE_SIGN.sub("", text)
    text, _ = apply_ocr_corrections(text)
    return text


def damage(text: str) -> float:
    """Share of words that still look broken (0 = clean). Text with no letters counts as fully damaged.
    Legacy-encoded (ASCII gibberish) text counts as fully damaged."""
    if legacy_encoded(text):
        return 1.0
    words = [w for w in text.split() if re.search(rf"[{_DEV}A-Za-z]", w)]
    if not words:
        return 1.0
    return sum(1 for w in words if _BAD.search(" " + w)) / len(words)


_LEGACY_EDGE = '.,;:!?()\'"‘’“”,-–—…/|।'
_LEGACY_INNER = re.compile("[^A-Za-z0-9'’-]|[À-ɏ]")


_LEGACY_FONT = re.compile(r"SHREE-?DEV|KRUTI|KIRTI|DEVLYS|CHANAKYA|WALKMAN|SHIVAJI", re.I)
_SHADOW_SHIFT = 1.5  # points: a redrawn (shadow/outline) copy of a span sits within this distance


def legacy_font_page(page: Any) -> bool:
    """True when most letters on the page come from a legacy non-Unicode Devanagari font.

    Catches short captions whose gibberish happens to look like plain Latin words (ehmOramOo).
    """
    legacy = other = 0
    try:
        blocks = page.get_text("dict")["blocks"]
    except Exception:  # pragma: no cover - unreadable page objects
        return False
    for block in blocks:
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                letters = sum(1 for c in span["text"] if c.isalpha())
                if _LEGACY_FONT.search(str(span.get("font", ""))):
                    legacy += letters
                else:
                    other += letters
    return legacy >= 3 and legacy > other


def legacy_encoded(text: str) -> bool:
    """True when the text layer is legacy non-Unicode Devanagari (Shree-Lipi, KrutiDev...), i.e. ASCII gibberish.

    In those fonts most "words" mix Latin letters with symbols or accented letters ({edOÝ‘mnyduMm,
    ‘hmamîQ´>), while real English words only carry punctuation at their edges. Pages with more
    Devanagari than Latin letters are Unicode pages, even when a few legacy words appear on them.
    """
    latin = [t for t in text.split() if re.search("[A-Za-z]", t)]
    if not latin:
        return False
    odd = sum(1 for t in latin if _LEGACY_INNER.search(t.strip(_LEGACY_EDGE)))
    latin_chars = sum(len(re.findall("[A-Za-z]", t)) for t in latin)
    dev_chars = len(_HAS_DEV.findall(text))
    if latin_chars <= dev_chars:
        return False
    if len(latin) < 3:  # a short caption such as "ehmOramOo"
        return odd == len(latin) and latin_chars >= 6
    return odd / len(latin) >= 0.35


def garbled(raw: str) -> bool:
    """True when a raw text layer shows the broken-font patterns (doubled signs or replacement glyphs)."""
    return bool(re.search(rf"\ufffd|([{_SIGNS}])\1", raw))


# ---------------------------------------------------------------- OCR
def tesseract_env() -> dict[str, str] | None:
    """Environment for Tesseract, or None to inherit this process's environment unchanged.

    On Windows a per-user install keeps its language data in %LOCALAPPDATA%\\Tesseract-OCR\\tessdata. When
    TESSDATA_PREFIX is not set, point Tesseract there if that folder holds language data.
    """
    if sys.platform != "win32" or os.environ.get("TESSDATA_PREFIX"):
        return None
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        return None
    folder = Path(local) / "Tesseract-OCR" / "tessdata"
    if not folder.is_dir() or not any(folder.glob("*.traineddata")):
        return None
    return {**os.environ, "TESSDATA_PREFIX": str(folder)}


def tesseract_command() -> str | None:
    """The Tesseract program: VLP_TESSERACT, then PATH, then the usual Windows install folders."""
    configured = os.environ.get("VLP_TESSERACT")
    if configured and Path(configured).is_file():
        return configured
    found = shutil.which("tesseract")
    if found:
        return found
    for candidate in WINDOWS_TESSERACT:
        if Path(candidate).is_file():
            return candidate
    return None


def ocr_status(lang: str = "mar") -> tuple[bool, str]:
    """(ready, plain reason when not ready)."""
    cmd = tesseract_command()
    if cmd is None:
        return False, "Marathi OCR isn't installed on this PC. Install Tesseract with Marathi once."
    try:
        out = subprocess.run([cmd, "--list-langs"], capture_output=True, timeout=30, check=False,
                                     env=tesseract_env())
    except (OSError, subprocess.SubprocessError):
        return False, "Marathi OCR isn't working on this PC. Reinstall Tesseract with Marathi."
    langs = set((out.stdout + out.stderr).decode("utf-8", "replace").split())
    if any(part not in langs for part in lang.split("+")):
        return False, "Marathi OCR isn't installed on this PC. Install Tesseract with Marathi once."
    return True, ""


def _tesseract(png: bytes, lang: str, extra: list[str]) -> str:
    cmd = tesseract_command()
    if cmd is None:
        raise OcrUnavailable(ocr_status(lang)[1])
    try:
        result = subprocess.run([cmd, "stdin", "stdout", "-l", lang, *extra], input=png, capture_output=True,
                                timeout=300, check=False, env=tesseract_env())
    except (OSError, subprocess.SubprocessError) as exc:
        raise OcrUnavailable("Marathi OCR isn't working on this PC. Reinstall Tesseract with Marathi.") from exc
    if result.returncode != 0:
        ready, reason = ocr_status(lang)
        raise OcrUnavailable(reason if not ready else "OCR could not read a page of the textbook.")
    return unicodedata.normalize("NFC", result.stdout.decode("utf-8", "replace"))


def column_regions(page: Any) -> list[Any] | None:
    """Clip rectangles in reading order when the page has two text columns, else None.

    Uses the text positions, which are right even when a legacy font makes the characters gibberish.
    """
    import pymupdf

    width, height = page.rect.width, page.rect.height
    blocks = [b for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
    if len(blocks) < 3:
        return None
    best: tuple[float, list[Any], list[Any], list[Any]] | None = None
    for i in range(36, 65):
        x = width * i / 100
        cross = [b for b in blocks if b[0] < x - 2 and b[2] > x + 2]
        left = [b for b in blocks if b[2] <= x + 2 and not any(b is c for c in cross)]
        right = [b for b in blocks if b[0] >= x - 2 and not any(b is c for c in cross)]
        if len(left) < 2 or len(right) < 2:
            continue
        gap = min(b[0] for b in right) - max(b[2] for b in left)
        overlap = (min(max(b[3] for b in left), max(b[3] for b in right))
                   - max(min(b[1] for b in left), min(b[1] for b in right)))
        if gap < 3 or overlap < 60:
            continue
        if best is None or gap > best[0]:
            best = (gap, cross, left, right)
    if best is None:
        return None
    _gap, cross, left, right = best
    top = min(min(b[1] for b in left), min(b[1] for b in right))
    bottom = max(max(b[3] for b in left), max(b[3] for b in right))
    above = [b for b in cross if b[3] <= top + 4]
    below = [b for b in cross if b[1] >= bottom - 4]
    if len(above) + len(below) != len(cross):
        return None  # something spans both columns in the middle
    split = (max(b[2] for b in left) + min(b[0] for b in right)) / 2
    regions = []
    y_start = 0.0
    if above:
        y_start = max(b[3] for b in above) + 2
        regions.append(pymupdf.Rect(0, 0, width, y_start))
    y_end = min(b[1] for b in below) - 2 if below else height
    regions.append(pymupdf.Rect(0, y_start, split, y_end))
    regions.append(pymupdf.Rect(split, y_start, width, y_end))
    if below:
        regions.append(pymupdf.Rect(0, y_end, width, height))
    return regions


def ocr_page_text(page: Any, lang: str = "mar") -> str:
    regions = column_regions(page)
    if regions:  # read each column on its own so the two columns are not read line by line across the page
        parts = [_tesseract(page.get_pixmap(dpi=300, clip=rect).tobytes("png"), lang, ["--psm", "6"]) for rect in regions]
        return chr(10).join(part.strip() for part in parts if part.strip())
    return _tesseract(page.get_pixmap(dpi=300).tobytes("png"), lang, ["--psm", "3"])


def _ocr_words_from_tsv(tsv: str, dx: float = 0.0, dy: float = 0.0, block_offset: int = 0
                        ) -> list[tuple[float, float, float, float, str, int]]:
    scale = 72 / 300
    words = []
    for line in tsv.splitlines()[1:]:
        cols = line.split("\t")
        if len(cols) < 12 or not cols[11].strip() or cols[0] != "5":
            continue
        left, top, width, height = (int(c) for c in cols[6:10])
        words.append((dx + left * scale, dy + top * scale, dx + (left + width) * scale, dy + (top + height) * scale,
                      cols[11].strip(), block_offset + int(cols[2])))
    return words


def ocr_page_words(page: Any, lang: str = "mar") -> list[tuple[float, float, float, float, str, int]]:
    """Words with boxes from Tesseract TSV, in PDF points, like PyMuPDF's words: (x0, y0, x1, y1, text, block)."""
    tsv = _tesseract(page.get_pixmap(dpi=300).tobytes("png"), lang, ["--psm", "3", "tsv"])
    return _ocr_words_from_tsv(tsv)


_PLAIN_NUMBER = re.compile(rf"^[{_DEV_DIGITS}0-9]{{1,3}}[.)]?$")


def _legacy_table_rows(page: Any) -> list[list[Any]]:
    """Rows of a legacy-encoded contents table: [number word, title words..., page word], top to bottom."""
    words = [w for w in page.get_text("words") if w[4].strip()]
    rows: list[list[Any]] = []
    for w in sorted(words, key=lambda w: ((w[1] + w[3]) / 2, w[0])):
        mid = (w[1] + w[3]) / 2
        for row in rows:
            if abs(row[0][6] - mid) < 5:
                row.append((*w[:6], mid))
                break
        else:
            rows.append([(*w[:6], mid)])
    table = []
    for row in rows:
        row.sort(key=lambda w: w[0])
        if len(row) >= 3 and _PLAIN_NUMBER.match(row[0][4].strip()) and PAGE_NUMBER.match(row[-1][4].strip()):
            table.append(row)
    return table


def legacy_page_words(page: Any, lang: str = "mar") -> list[tuple[float, float, float, float, str, int]]:
    """OCR words for a legacy-encoded page.

    A contents table is read row by row: the table rules make whole-page OCR drop or garble rows, while the
    legacy text layer still gives the exact position of every row, and its numbers are ordinary digits.
    Other pages are read column by column when they have two columns.
    """
    import pymupdf

    table = _legacy_table_rows(page)
    if len(table) >= 3:
        out: list[tuple[float, float, float, float, str, int]] = []
        top = min(row[0][1] for row in table)
        head = pymupdf.Rect(0, 0, page.rect.width, max(1.0, top - 3))
        tsv = _tesseract(page.get_pixmap(dpi=300, clip=head).tobytes("png"), lang, ["--psm", "6", "tsv"])
        out.extend(_ocr_words_from_tsv(tsv))
        for index, row in enumerate(table):
            number, page_word = row[0], row[-1]
            title = row[1:-1]
            block = 100 + index
            y0, y1 = min(w[1] for w in row), max(w[3] for w in row)
            out.append((number[0], y0, number[2], y1, number[4].strip(), block))
            clip = pymupdf.Rect(min(w[0] for w in title) - 6, y0 - 4, max(w[2] for w in title) + 6, y1 + 4)
            text = _tesseract(page.get_pixmap(dpi=300, clip=clip).tobytes("png"), lang, ["--psm", "7"]).strip()
            text = " ".join(text.split())
            if text:
                out.append((title[0][0], y0, title[-1][2], y1, text, block))
            out.append((page_word[0], y0, page_word[2], y1, page_word[4].strip(), block))
        return out
    regions = column_regions(page)
    if regions:
        words_out: list[tuple[float, float, float, float, str, int]] = []
        for index, rect in enumerate(regions):
            tsv = _tesseract(page.get_pixmap(dpi=300, clip=rect).tobytes("png"), lang, ["--psm", "6", "tsv"])
            words_out.extend(_ocr_words_from_tsv(tsv, rect.x0, rect.y0, 1000 * index))
        return words_out
    return ocr_page_words(page, lang)


def _shadow_repeats(page: Any) -> Counter[str]:
    """Words that are drawn again at the same place (shadow or outline text): {word: number of copies}."""
    repeats: Counter[str] = Counter()
    spans: list[tuple[str, float, float]] = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                text = span["text"]
                if not text.strip():
                    continue
                x, y = span["bbox"][0], span["bbox"][1]
                if any(t == text and abs(x - sx) <= _SHADOW_SHIFT and abs(y - sy) <= _SHADOW_SHIFT for t, sx, sy in spans):
                    repeats.update(text.split())
                else:
                    spans.append((text, x, y))
    words = Counter((w[4], round(w[0], 1), round(w[1], 1)) for w in page.get_text("words") if w[4].strip())
    for (text, _x, _y), count in words.items():
        if count > 1:
            repeats[text] = max(repeats[text], count - 1)
    # a lone dash or bullet drawn twice is not worth touching
    return Counter({text: count for text, count in repeats.items() if re.search(rf"[{_DEV}A-Za-z0-9{_DEV_DIGITS}]", text)})


def drop_shadow_words(page: Any, words: list[Any]) -> list[Any]:
    """Words without redrawn copies (shadow or outline text drawn again at the same place)."""
    budget = _shadow_repeats(page)
    if not budget:
        return words
    seen: set[tuple[str, float, float]] = set()
    out = []
    for w in words:
        key = (w[4], round(w[0], 1), round(w[1], 1))
        if key in seen and budget[w[4]] > 0:
            budget[w[4]] -= 1
            continue
        seen.add(key)
        out.append(w)
    return out


def shadow_free_text(page: Any) -> str | None:
    """Page text (get_text(sort=True)) with redrawn shadow/outline copies removed, or None when there are none.

    A redrawn copy shows up in the sorted text as the word written twice in a row (ऐका.ऐका., ListenListen).
    Only those repeats are removed, so the layout stays as it was.
    """
    repeats = _shadow_repeats(page)
    if not repeats:
        return None
    raw = str(page.get_text(sort=True))
    for text in sorted(repeats, key=len, reverse=True):
        doubled = text + text
        while doubled in raw:
            raw = raw.replace(doubled, text)
    # a copy can also land apart from its original, pushed past a chapter badge: आपले शरीरO२आपले
    lines = raw.split(chr(10))
    for i, line in enumerate(lines):
        for text in sorted(repeats, key=len, reverse=True):
            stripped = line.rstrip()
            if not stripped.endswith(text) or len(stripped) == len(text):
                continue
            head = stripped[: -len(text)]
            if re.search(rf"(?:^|\s){re.escape(text)}(?:\s|$)", head) and re.search(
                rf"O[{_DEV_DIGITS}]+$", head
            ):
                lines[i] = head + line[len(stripped):]
    return chr(10).join(lines)


# ---------------------------------------------------------------- pages
def open_pdf(path: Path) -> Any:
    try:
        import pymupdf
    except ImportError as exc:  # pragma: no cover - the sources extra is installed with the dashboard
        raise TextbookError("Reading PDFs needs PyMuPDF. Reinstall the pipeline with its sources extra.") from exc
    try:
        return pymupdf.open(path)
    except Exception as exc:  # damaged or encrypted PDF
        raise TextbookError(f"The PDF {path.name} cannot be opened. It may be damaged.") from exc


def page_text(doc: Any, number: int, *, lang: str = "mar", allow_ocr: bool = True) -> tuple[str, str]:
    """(clean-ish text, how it was read: "text" or "ocr") for 1-based PDF page ``number``."""
    page = doc[number - 1]
    raw = shadow_free_text(page)
    if raw is None:
        raw = page.get_text(sort=True)
    fixed = repair_text(raw)
    legacy = legacy_encoded(fixed) or (bool(raw.strip()) and legacy_font_page(page))
    if fixed.strip() and not legacy and damage(fixed) <= 0.04:
        return fixed, "text"
    if not allow_ocr:
        return fixed, "text"
    if not raw.strip() or legacy or damage(fixed) > 0.04:
        ocr = ocr_page_text(page, lang)
        if legacy and legacy_encoded(ocr):
            return fixed, "text"  # OCR could not do better (for example an English page misread)
        return ocr, "ocr"
    return fixed, "text"  # pragma: no cover


def page_words(doc: Any, number: int, *, lang: str = "mar", allow_ocr: bool = True
               ) -> tuple[list[tuple[float, float, float, float, str, int]], str]:
    page = doc[number - 1]
    words = [(w[0], w[1], w[2], w[3], repair_text(w[4]).strip(), int(w[5]))
             for w in drop_shadow_words(page, page.get_text("words"))]
    words = [w for w in words if w[4]]
    text = " ".join(w[4] for w in words)
    legacy = legacy_encoded(text) or (bool(words) and legacy_font_page(page))
    if words and not legacy and damage(text) <= 0.04:
        return words, "text"
    if not allow_ocr:
        return words, "text"
    if legacy:
        return legacy_page_words(page, lang), "ocr"
    return ocr_page_words(page, lang), "ocr"


# ---------------------------------------------------------------- contents page
CONTENTS_CACHE_VERSION = 2  # bump when contents parsing changes, so cached results are read again
CACHE_VERSION_KEY = "parser_version"


@dataclass
class Chapter:
    number: int
    title: str
    page: int                     # printed page where it starts
    end: int | None = None        # printed last page
    pdf_start: int | None = None  # 1-based PDF page numbers
    pdf_end: int | None = None

    @property
    def pages(self) -> str:
        if self.end and self.end != self.page:
            return f"{self.page}–{self.end}"
        return str(self.page)


@dataclass
class Contents:
    book: str                     # file name
    sha256: str
    contents_pages: list[int] = field(default_factory=list)
    chapters: list[Chapter] = field(default_factory=list)
    offset: int | None = None     # pdf page = printed page + offset
    method: str = "text"
    problem: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {**asdict(self), "chapters": [{**asdict(c), "pages": c.pages} for c in self.chapters]}

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Contents:
        chapters = [Chapter(**{k: v for k, v in c.items() if k != "pages"}) for c in data.get("chapters", [])]
        fields = {k: v for k, v in data.items() if k not in ("chapters", CACHE_VERSION_KEY)}
        return cls(**{**fields, "chapters": chapters})


def _rows(words: list[tuple[float, float, float, float, str, int]]
          ) -> list[tuple[int, float, list[tuple[float, str]]]]:
    """Group words into visual rows per block: [(block, y, [(x0, text), ...]), ...] top to bottom."""
    rows: list[tuple[int, float, list[tuple[float, str]]]] = []
    for x0, y0, _x1, y1, text, block in sorted(words, key=lambda w: (w[5], (w[1] + w[3]) / 2, w[0])):
        mid = (y0 + y1) / 2
        for i, (b, y, items) in enumerate(rows):
            if b == block and abs(y - mid) < 5:
                items.append((x0, text))
                rows[i] = (b, y, items)
                break
        else:
            rows.append((block, mid, [(x0, text)]))
    return [(b, y, sorted(items)) for b, y, items in sorted(rows, key=lambda r: (r[0], r[1]))]


def _clean_title(title: str) -> str:
    title = re.sub(r"[.…·_]{2,}", " ", title)
    return " ".join(title.split()).strip(" -–:.")


def parse_contents_rows(words: list[tuple[float, float, float, float, str, int]]
                        ) -> list[tuple[int | None, str, int]]:
    """[(chapter number or None for an unnumbered entry, title, printed start page)] from contents-page words."""
    entries: list[tuple[int | None, str, int]] = []
    last_block = None
    last: list[Any] | None = None
    last_y = 0.0
    for block, y, items in _rows(words):
        tokens = [t for _x, t in items]
        if block != last_block:
            last = None
            last_block = block
        if not tokens:
            continue
        if tokens[0] in {"-", "–", "—"} or tokens[0].startswith(("-", "–")):
            last = None  # author line
            continue
        number: int | None = None
        body = tokens
        match = _ENTRY_NUMBER.match(tokens[0])
        glued = re.match(rf"^([0-9{_DEV_DIGITS}]{{1,2}})\.(\S+)$", tokens[0])
        if match:
            number, body = to_int(match.group(1)), tokens[1:]
        elif glued:
            number, body = to_int(glued.group(1)), [glued.group(2), *tokens[1:]]
        elif tokens[0] in _BULLETS:
            body = tokens[1:]
        elif last is not None and not PAGE_NUMBER.match(tokens[-1]) and len(tokens) <= 5 and y - last_y < 26:
            last[1] = _clean_title(last[1] + " " + " ".join(tokens))  # wrapped title
            last_y = y
            continue
        else:
            last = None
            continue
        if len(body) < 2 or not PAGE_NUMBER.match(body[-1]):
            last = None
            continue
        title = _clean_title(" ".join(body[:-1]))
        if not title or not re.search(rf"[{_DEV}A-Za-z]", title):
            continue
        last = [number, title, to_int(body[-1])]
        last_y = y
        entries.append(last)  # type: ignore[arg-type]
    return [(e[0], e[1], e[2]) for e in entries]


Word4 = tuple[float, float, float, float, str, int]

_BARE_NUMBER = re.compile(rf"^[{_DEV_DIGITS}0-9]{{1,2}}$")
_PAGE_RANGE = re.compile(rf"^([{_DEV_DIGITS}0-9]{{1,3}})\s*[-\u2013\u2014]\s*([{_DEV_DIGITS}0-9]{{1,3}})$")
_SUBUNIT = re.compile(rf"^([{_DEV_DIGITS}0-9]{{1,2}})\.([{_DEV_DIGITS}0-9]{{1,2}})$")


def _visual_rows(words: list[Word4], tol: float = 5.0) -> list[list[tuple[float, float, str]]] :
    """Words grouped into visual rows across blocks, top to bottom, each row left to right: [(x0, x1, text)]."""
    rows: list[list[Any]] = []  # [mid, items]
    for w in sorted(words, key=lambda w: ((w[1] + w[3]) / 2, w[0])):
        mid = (w[1] + w[3]) / 2
        for row in rows:
            if abs(row[0] - mid) < tol:
                row[1].append((w[0], w[2], w[4]))
                break
        else:
            rows.append([mid, [(w[0], w[2], w[4])]])
    return [sorted(items) for _mid, items in rows]


def _numbered(entries: list[tuple[int | None, str, int]]) -> int:
    return len({n for n, _t, _p in entries if n is not None})


def parse_table_contents(words: list[Word4]) -> tuple[list[tuple[int | None, str, int]], dict[int, int]]:
    """Contents tables whose number column has no dot ("\u0967") and whose pages may be ranges ("\u0967-\u0967\u096d").

    Returns (entries, {start page: end page})."""
    entries: list[tuple[int | None, str, int]] = []
    ends: dict[int, int] = {}
    for items in _visual_rows(words):
        tokens = [t for _a, _b, t in items]
        if len(tokens) < 3 or not (_BARE_NUMBER.match(tokens[0]) or _ENTRY_NUMBER.match(tokens[0])):
            continue
        last = tokens[-1]
        range_match = _PAGE_RANGE.match(last)
        if range_match:
            start, end = to_int(range_match.group(1)), to_int(range_match.group(2))
        elif PAGE_NUMBER.match(last):
            start, end = to_int(last), None
        else:
            continue
        if end is not None and end < start:
            continue
        title = _clean_title(" ".join(tokens[1:-1]))
        if not title or not re.search(rf"[{_DEV}A-Za-z]", title):
            continue
        match = _ENTRY_NUMBER.match(tokens[0])
        number = to_int(match.group(1)) if match else to_int(tokens[0])
        entries.append((number, title, start))
        if end is not None:
            ends[start] = end
    return entries, ends


def parse_subunit_contents(words: list[Word4]) -> list[tuple[int | None, str, int]]:
    """Contents laid out in columns with unit.subunit numbers ("1.1 Back to School 1"), such as English books.

    Each subunit becomes a chapter, numbered 1, 2, 3... in unit and subunit order."""
    found: list[tuple[int, int, str, int]] = []
    for items in _visual_rows(words):
        starts = [i for i, (_a, _b, t) in enumerate(items) if _SUBUNIT.match(t)]
        for k, i in enumerate(starts):
            stop = starts[k + 1] if k + 1 < len(starts) else len(items)
            segment = [t for _a, _b, t in items[i + 1:stop]]
            # the page number ends the segment; anything after it ("UNIT TWO") belongs to a heading
            page_at = next((j for j, t in enumerate(segment) if PAGE_NUMBER.match(t)), None)
            if page_at is None or page_at == 0:
                continue
            title = _clean_title(" ".join(segment[:page_at]))
            if not title or not re.search(rf"[{_DEV}A-Za-z]", title):
                continue
            m = _SUBUNIT.match(items[i][2])
            assert m is not None
            found.append((to_int(m.group(1)), to_int(m.group(2)), title, to_int(segment[page_at])))
    unique: dict[tuple[int, int], tuple[int, int, str, int]] = {}
    for item in found:
        unique.setdefault((item[0], item[1]), item)
    ordered = sorted(unique.values(), key=lambda e: (e[0], e[1]))
    return [(n, title, page) for n, (_u, _s, title, page) in enumerate(ordered, start=1)]


def parse_contents(words: list[Word4]) -> tuple[list[tuple[int | None, str, int]], dict[int, int]]:
    """parse_contents_rows, then the table and unit.subunit layouts when that finds fewer than 3 numbered entries."""
    entries = parse_contents_rows(words)
    if _numbered(entries) >= 3:
        return entries, {}
    table, ends = parse_table_contents(words)
    subunits = parse_subunit_contents(words)
    best = max((table, subunits), key=_numbered)
    if _numbered(best) > _numbered(entries):
        return best, (ends if best is table else {})
    return entries, {}


def title_core(title: str) -> str:
    """Title without a trailing kind in brackets, e.g. 'तिरंगा (कविता)' -> 'तिरंगा'."""
    return re.sub(r"\s*\([^)]*\)\s*$", "", title).strip() or title


def deduplicate_chapters(chapters: list[Chapter]) -> tuple[list[Chapter], list[dict[str, Any]]]:
    """Remove duplicate chapters sharing the same repaired normalized title or start page.

    Catches OCR-induced duplicate TOC entries such as lesson-0201 and lesson-0302
    both resolving to 'श्रावण महिन्यात'.
    """
    kept: list[Chapter] = []
    dropped: list[dict[str, Any]] = []
    seen_titles: dict[str, Chapter] = {}
    seen_pages: dict[int, Chapter] = {}
    for ch in chapters:
        clean_title = repair_text(ch.title)
        key = squash(title_core(clean_title))
        dup_of: Chapter | None = None
        reason = ""
        if key and key in seen_titles:
            dup_of = seen_titles[key]
            reason = "duplicate_title"
        elif ch.page in seen_pages and key and squash(title_core(seen_pages[ch.page].title)) == key:
            dup_of = seen_pages[ch.page]
            reason = "duplicate_page_and_title"
        if dup_of is not None:
            dropped.append({
                "dropped_number": ch.number,
                "dropped_title": ch.title,
                "kept_number": dup_of.number,
                "kept_title": dup_of.title,
                "reason": reason,
            })
            continue
        cleaned = Chapter(
            number=ch.number,
            title=clean_title,
            page=ch.page,
            end=ch.end,
            pdf_start=ch.pdf_start,
            pdf_end=ch.pdf_end,
        )
        kept.append(cleaned)
        if key:
            seen_titles[key] = cleaned
        seen_pages[ch.page] = cleaned
    return kept, dropped


def deduplicate_episode_entries(episodes: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Deduplicate episode records (such as duplicate lesson-0201 / lesson-0302) by repaired title."""
    kept: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    seen_keys: dict[str, dict[str, Any]] = {}
    for ep in episodes:
        raw_title = str(ep.get("topic") or ep.get("title") or "")
        clean_title = repair_text(raw_title)
        key = squash(title_core(clean_title))
        if key and key in seen_keys:
            dropped.append({
                "dropped_id": ep.get("id") or ep.get("episode"),
                "dropped_title": raw_title,
                "kept_id": seen_keys[key].get("id") or seen_keys[key].get("episode"),
                "kept_title": seen_keys[key].get("topic") or seen_keys[key].get("title"),
                "reason": "duplicate_title",
            })
            continue
        entry = dict(ep)
        if "topic" in entry:
            entry["topic"] = clean_title
        if "title" in entry:
            entry["title"] = clean_title
        kept.append(entry)
        if key:
            seen_keys[key] = entry
    return kept, dropped


def squash(text: str) -> str:
    """Letters only, for matching titles against page text."""
    return re.sub(rf"[^{_DEV}A-Za-z]", "", unicodedata.normalize("NFC", text)).casefold().translate(
        str.maketrans("", "", "\u093c"))


def sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_contents(path: Path, *, lang: str = "mar", allow_ocr: bool = True, scan_pages: int = 20) -> Contents:
    """Find the contents page(s) and the chapters with their page ranges. Never raises for an unreadable book:
    the reason is in ``problem``."""
    contents = Contents(book=path.name, sha256=sha256_path(path))
    doc = open_pdf(path)
    try:
        ocr_ready = allow_ocr and ocr_status(lang)[0]
        found: list[int] = []
        words: list[tuple[float, float, float, float, str, int]] = []
        method = "text"
        for number in range(1, min(scan_pages, doc.page_count) + 1):
            page_words_, how = page_words(doc, number, lang=lang, allow_ocr=False)
            text = " ".join(w[4] for w in page_words_)
            if not (page_words_ and damage(text) <= 0.04) and ocr_ready:
                page_words_, how = page_words(doc, number, lang=lang, allow_ocr=True)
                text = " ".join(w[4] for w in page_words_)
            low = text.casefold()
            # the heading may come late in the text order (English "INDEX" is drawn after the columns)
            heading = any(word in low for word in CONTENTS_WORDS)
            entries = parse_contents(page_words_)[0] if (heading or found) else []
            if (heading and entries) or (found and found[-1] == number - 1 and len(entries) >= 3):
                found.append(number)
                words.extend((w[0], w[1], w[2], w[3], w[4], w[5] + 1000 * number) for w in page_words_)
                method = "ocr" if how == "ocr" else method
            elif found:
                break
        contents.contents_pages = found
        contents.method = method
        if not found:
            contents.problem = "The contents page of this textbook could not be found or read" + (
                "." if ocr_ready or not allow_ocr
                else ". Marathi OCR isn't installed on this PC, which may help. Install Tesseract with Marathi once.")
            return contents
        parsed, range_ends = parse_contents(words)
        numbered = sorted({(page, number, title) for number, title, page in parsed if number is not None})
        if len(numbered) < 3:
            contents.problem = "The contents page was found, but its chapter list could not be read."
            return contents
        starts = sorted({page for _number, _title, page in parsed})
        chapters: list[Chapter] = []
        seen: set[int] = set()
        for page, number, title in numbered:
            if number in seen:
                continue
            seen.add(number)
            later = [s for s in starts if s > page]
            end = (later[0] - 1) if later else range_ends.get(page)
            chapters.append(Chapter(number=number, title=repair_text(title), page=page, end=end))
        deduped, _ = deduplicate_chapters(sorted(chapters, key=lambda c: c.number))
        contents.chapters = deduped
        contents.offset = _find_offset(doc, contents, lang=lang, allow_ocr=ocr_ready)
        last_pdf = doc.page_count
        for c in contents.chapters:
            if contents.offset is None:
                continue
            c.pdf_start = c.page + contents.offset
            end = c.end if c.end is not None else min(c.page + 7, last_pdf - contents.offset)
            c.end = end
            c.pdf_end = min(end + contents.offset, last_pdf)
            if not 1 <= c.pdf_start <= c.pdf_end:
                c.pdf_start = c.pdf_end = None
        if contents.offset is None:
            contents.problem = ("The chapters were found, but their pages could not be matched in the book. "
                                "The lessons can still be added.")
        return contents
    finally:
        doc.close()


def _find_offset(doc: Any, contents: Contents, *, lang: str, allow_ocr: bool) -> int | None:
    after = max(contents.contents_pages) if contents.contents_pages else 0
    votes: Counter[int] = Counter()
    texts: dict[int, str] = {}
    for c in contents.chapters[:8]:
        core = squash(title_core(c.title))
        if len(core) < 3:
            continue
        for number in range(max(after + 1, c.page), min(doc.page_count, c.page + 40) + 1):
            if number not in texts:
                texts[number] = squash(page_text(doc, number, lang=lang, allow_ocr=False)[0][:600])
            if core in texts[number]:
                votes[number - c.page] += 1
                break
    if not votes and allow_ocr and contents.chapters:
        c = contents.chapters[0]
        core = squash(title_core(c.title))
        for number in range(max(after + 1, c.page), min(doc.page_count, c.page + 20) + 1):
            if core and core in squash(ocr_page_text(doc[number - 1], lang)[:600]):
                votes[number - c.page] += 1
                break
    if not votes:
        return None
    offset, count = votes.most_common(1)[0]
    return offset if count >= 1 else None


# ---------------------------------------------------------------- syllabus
_SYLLABUS_ITEM = re.compile(rf"^\s*(?:[0-9{_DEV_DIGITS}]{{1,3}}[.)]|[•●▪■*\-–])\s*(.+)$")


def syllabus_text(path: Path, *, lang: str = "mar", allow_ocr: bool = True, max_pages: int = 12) -> str:
    if path.suffix.lower() in (".txt", ".md"):
        return path.read_text(encoding="utf-8", errors="replace")[:200_000]
    doc = open_pdf(path)
    try:
        ocr_ready = allow_ocr and ocr_status(lang)[0]
        return "\n".join(page_text(doc, n, lang=lang, allow_ocr=ocr_ready)[0]
                         for n in range(1, min(max_pages, doc.page_count) + 1))
    finally:
        doc.close()


def match_syllabus(chapters: list[Chapter], text: str) -> tuple[dict[int, bool], list[str]]:
    """({chapter number: on the syllabus}, syllabus topics with no chapter). Plain substring and word matching."""
    squashed = squash(text)
    on = {c.number: bool(squash(title_core(c.title))) and squash(title_core(c.title)) in squashed for c in chapters}
    cores = [squash(title_core(c.title)) for c in chapters]
    missing: list[str] = []
    for line in text.splitlines():
        match = _SYLLABUS_ITEM.match(line)
        if not match:
            continue
        topic = " ".join(match.group(1).split()).strip(" .:-–")
        key = squash(topic)
        if not 3 <= len(topic) <= 80 or len(key) < 3:
            continue
        if any(core and (core in key or key in core) for core in cores):
            continue
        if topic not in missing:
            missing.append(topic)
    return on, missing[:40]


# ---------------------------------------------------------------- cache
def cached_contents(path: Path, cache: Path, *, lang: str = "mar", allow_ocr: bool = True) -> Contents:
    """read_contents with a JSON cache keyed by the PDF's sha256 (output/ only; never committed)."""
    digest = sha256_path(path)
    store: dict[str, Any] = {}
    if cache.is_file():
        try:
            store = json.loads(cache.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            store = {}
    hit = store.get(digest)
    # entries written by an older parser (before version 2) may hold a stale "contents not found"
    if isinstance(hit, dict) and hit.get(CACHE_VERSION_KEY) != CONTENTS_CACHE_VERSION:
        hit = None
    if isinstance(hit, dict) and not (hit.get("problem") and "OCR isn't installed" in str(hit.get("problem"))
                                      and allow_ocr and ocr_status(lang)[0]):
        try:
            return Contents.from_json(hit)
        except (TypeError, ValueError):
            pass
    result = read_contents(path, lang=lang, allow_ocr=allow_ocr)
    store[digest] = {**result.to_json(), CACHE_VERSION_KEY: CONTENTS_CACHE_VERSION}
    cache.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_suffix(".tmp")
    tmp.write_text(json.dumps(store, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, cache)
    return result
