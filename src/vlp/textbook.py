"""Read a school textbook PDF by fixed rules: its contents page, chapter pages and clean text. No AI.

Balbharati PDFs carry a broken text layer for Marathi: copied text shows doubled vowel signs (पााठ्यपुुस्तक),
replacement glyphs after the i-sign (नि�र्णय) and doubled consonants after a reph (वर्षष). The damage follows a
small number of fixed patterns, so :func:`repair_text` undoes it. Pages whose text layer is missing or still damaged
after repair are read with Tesseract OCR (Marathi language data ``mar``) when it is installed.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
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


def repair_text(text: str) -> str:
    """Undo the fixed damage patterns of broken Devanagari text layers. Clean text passes through unchanged."""
    text = unicodedata.normalize("NFC", text).replace("\u200c", "").replace("\u200d", "")
    if _HAS_DEV.search(text):
        text = text.translate(_BENGALI_TO_DEV_SIGNS)
    text = _THIN_SPACES.sub(" ", text)
    text = _JUNK_AFTER_DEV.sub("", text)
    text = _SEMICOLON_IN_WORD.sub("", text)
    text = _SPLIT_DUP_SIGN.sub(r"\1", text)
    text = _SPLIT_LEADING_SIGN.sub(r"\1", text)
    text = _DUP_SIGN.sub(r"\1", text)
    text = _DUP_AFTER_REPH.sub(r"\1\2", text)
    text = _SPLIT_AFTER_ANUSVARA.sub(r"\1", text)
    text = _LONE_SIGN.sub("", text)
    return text


def damage(text: str) -> float:
    """Share of words that still look broken (0 = clean). Text with no letters counts as fully damaged."""
    words = [w for w in text.split() if re.search(rf"[{_DEV}A-Za-z]", w)]
    if not words:
        return 1.0
    return sum(1 for w in words if _BAD.search(" " + w)) / len(words)


def garbled(raw: str) -> bool:
    """True when a raw text layer shows the broken-font patterns (doubled signs or replacement glyphs)."""
    return bool(re.search(rf"\ufffd|([{_SIGNS}])\1", raw))


# ---------------------------------------------------------------- OCR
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
        out = subprocess.run([cmd, "--list-langs"], capture_output=True, timeout=30, check=False)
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
                                timeout=300, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise OcrUnavailable("Marathi OCR isn't working on this PC. Reinstall Tesseract with Marathi.") from exc
    if result.returncode != 0:
        ready, reason = ocr_status(lang)
        raise OcrUnavailable(reason if not ready else "OCR could not read a page of the textbook.")
    return unicodedata.normalize("NFC", result.stdout.decode("utf-8", "replace"))


def ocr_page_text(page: Any, lang: str = "mar") -> str:
    return _tesseract(page.get_pixmap(dpi=300).tobytes("png"), lang, ["--psm", "3"])


def ocr_page_words(page: Any, lang: str = "mar") -> list[tuple[float, float, float, float, str, int]]:
    """Words with boxes from Tesseract TSV, in PDF points, like PyMuPDF's words: (x0, y0, x1, y1, text, block)."""
    scale = 72 / 300
    tsv = _tesseract(page.get_pixmap(dpi=300).tobytes("png"), lang, ["--psm", "3", "tsv"])
    words = []
    for line in tsv.splitlines()[1:]:
        cols = line.split("\t")
        if len(cols) < 12 or not cols[11].strip() or cols[0] != "5":
            continue
        left, top, width, height = (int(c) for c in cols[6:10])
        words.append((left * scale, top * scale, (left + width) * scale, (top + height) * scale, cols[11].strip(),
                      int(cols[2])))
    return words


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
    raw = page.get_text(sort=True)
    fixed = repair_text(raw)
    if fixed.strip() and damage(fixed) <= 0.04:
        return fixed, "text"
    if not allow_ocr:
        return fixed, "text"
    if not raw.strip() or damage(fixed) > 0.04:
        return ocr_page_text(page, lang), "ocr"
    return fixed, "text"  # pragma: no cover


def page_words(doc: Any, number: int, *, lang: str = "mar", allow_ocr: bool = True
               ) -> tuple[list[tuple[float, float, float, float, str, int]], str]:
    page = doc[number - 1]
    words = [(w[0], w[1], w[2], w[3], repair_text(w[4]).strip(), int(w[5])) for w in page.get_text("words")]
    words = [w for w in words if w[4]]
    text = " ".join(w[4] for w in words)
    if words and damage(text) <= 0.04:
        return words, "text"
    if not allow_ocr:
        return words, "text"
    return ocr_page_words(page, lang), "ocr"


# ---------------------------------------------------------------- contents page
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
        return cls(**{**{k: v for k, v in data.items() if k != "chapters"}, "chapters": chapters})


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


def title_core(title: str) -> str:
    """Title without a trailing kind in brackets, e.g. 'तिरंगा (कविता)' -> 'तिरंगा'."""
    return re.sub(r"\s*\([^)]*\)\s*$", "", title).strip() or title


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
            heading = any(word in low[:400] for word in CONTENTS_WORDS)
            entries = parse_contents_rows(page_words_) if (heading or found) else []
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
        parsed = parse_contents_rows(words)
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
            chapters.append(Chapter(number=number, title=title, page=page, end=(later[0] - 1) if later else None))
        contents.chapters = sorted(chapters, key=lambda c: c.number)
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
    if isinstance(hit, dict) and not (hit.get("problem") and "OCR isn't installed" in str(hit.get("problem"))
                                      and allow_ocr and ocr_status(lang)[0]):
        try:
            return Contents.from_json(hit)
        except (TypeError, ValueError):
            pass
    result = read_contents(path, lang=lang, allow_ocr=allow_ocr)
    store[digest] = result.to_json()
    cache.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_suffix(".tmp")
    tmp.write_text(json.dumps(store, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, cache)
    return result
