"""Find the PDF pages of source files that mention one syllabus sub-topic (source list with file and page)."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

# Distinctive words that name each official sub-topic in source material. A page is recorded only
# when one of these words is actually read on that page; otherwise the page stays MISSING.
SUBTOPIC_PAGE_TERMS: dict[str, tuple[str, ...]] = {
    "1.1": ("उतारा", "उताऱ्या"),
    "1.2": ("कविता", "कविते"),
    "1.3": ("संवाद", "संवादा"),
    "1.4": ("परिच्छेद",),
    "1.5": ("जाहिरात",),
    "2.1": ("समानार्थी", "समान अर्थ",),
    "2.2": ("विरुद्धार्थी", "विरूद्धार्थी", "विरुध्दार्थी", "विरूध्दार्थी", "विरुदूधार्थी", "विरुद्ध अर्थ", "विरूद्ध अर्थ"),
    "2.3": ("समूहदर्शक", "समूहुदर्शक"),
    "2.4": ("शब्दसमूहाबद्दल", "शब्दसमूहासाठी", "शब्दसमूहाकरिता"),
    "2.5": ("आलंकारिक",),
    "2.6": ("जोडशब्द",),
    "2.7": ("शब्दकोडे", "शब्दकोडी", "शब्दकोड्या"),
    "2.8": ("भिन्न अर्थ", "वेगवेगळे अर्थ", "वेगवेगळा अर्थ", "एका शब्दाचे दोन अर्थ", "योग्य अर्थ"),
    "2.9": ("अक्षरांपासून", "अक्षरे जुळवून", "अक्षर जुळवून", "अक्षरे अनुक्रमे"),
    "2.10": ("पिल्लाला काय", "घराला काय", "आवाजाला काय", "पिलू दर्शक", "घर दर्शक", "ध्वनी दर्शक"),
    "2.11": ("म्हण ", "म्हणी"),
    "2.12": ("वाक्प्रचार", "वाकूप्रचार", "वाकप्रचार", "वाकृप्रचार"),
    "3.1": ("वर्णमाला", "वर्णमाले"),
    "3.2": ("शब्दकोश", "शब्दकोशा"),
    "3.3": ("शब्दाची जात", "शब्दांच्या जाती", "नाम ओळखा", "नामांची", "सर्वनाम", "विशेषण", "क्रियापद ओळखा"),
    "3.4": ("लिंग", "लिंगी"),
    "3.5": ("वचन", "एकवचन", "अनेकवचन"),
    "3.6": ("काळ ", "काळातील", "काळ ओळख"),
    "3.7": ("विरामचिन्ह", "विरामचिन्हे"),
    "3.8": ("उद्देश्य", "उद्देश", "विधेय", "वाक्यांचे भाग"),
    "3.9": ("शुद्ध शब्द", "अशुद्ध", "शुद्धलेखन"),
    "3.10": ("प्रत्यय", "उपसर्ग"),
    "4": ("म्हणीचे नाव", "पुस्तकाचे नाव", "टोपणनाव", "लेखक", "कवी", "कवयित्री", "किताब"),
}


_DIGESTS: dict[tuple[str, int, int], str] = {}
_PAGE_TEXTS: dict[tuple[str, str], list[str]] = {}


def _remember_pages(key: tuple[str, str], texts: list[str]) -> None:
    if len(_PAGE_TEXTS) >= 64:
        _PAGE_TEXTS.clear()
    _PAGE_TEXTS[key] = list(texts)


_DAMAGED = re.compile(r"[\ufffd\x00-\x08\x0e-\x1f]")


def _cache_dir(series_root: Path) -> Path:
    """Shared cache of page text, keyed by PDF hash, so the same PDF is read with OCR only once.

    VLP_SOURCE_PAGE_CACHE overrides the location. Falls back to the project output folder.
    """
    override = os.environ.get("VLP_SOURCE_PAGE_CACHE")
    candidates = [Path(override)] if override else [Path.home() / ".cache" / "vlp" / "source-pages"]
    candidates.append(series_root / "output" / ".cache" / "source-pages")
    for path in candidates:
        try:
            path.mkdir(parents=True, exist_ok=True)
            return path
        except OSError:
            continue
    return candidates[-1]


def pdf_page_texts(
    pdf: Path,
    cache_root: Path,
    *,
    ocr_lang: str = "mar",
    cache_only: bool = False,
) -> list[str]:
    """Text of every PDF page (1-based order). Uses the text layer, OCR for scanned or legacy-font pages.

    Results are cached by file hash so a source is read once. Returns [] when the PDF cannot be read.
    """
    # Hashing reads the whole PDF. Remember the hash while the file's size and time are unchanged,
    # so repeated Planner lookups of the same source do not re-read large textbooks.
    try:
        stat = pdf.stat()
    except OSError:
        return []
    stamp_key = (str(pdf.resolve()), stat.st_mtime_ns, stat.st_size)
    digest = _DIGESTS.get(stamp_key)
    if digest is None:
        try:
            digest = hashlib.sha256(pdf.read_bytes()).hexdigest()[:20]
        except OSError:
            return []
        if len(_DIGESTS) >= 256:
            _DIGESTS.clear()
        _DIGESTS[stamp_key] = digest
    memory_key = (digest, ocr_lang)
    remembered = _PAGE_TEXTS.get(memory_key)
    if remembered is not None:
        return list(remembered)
    cache = _cache_dir(cache_root) / f"{digest}-{ocr_lang}.json"
    if cache.is_file():
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
            if isinstance(data, list):
                cached_texts = [str(p) for p in data]
                _remember_pages(memory_key, cached_texts)
                return list(cached_texts)
        except (OSError, ValueError):
            pass
    if cache_only:
        return []
    try:
        import pymupdf
    except ImportError:  # pragma: no cover
        try:
            import fitz as pymupdf  # type: ignore[no-redef]
        except ImportError:
            return []
    texts: list[str] = []
    ocr_incomplete = False
    try:
        doc = pymupdf.open(pdf)
    except Exception:
        return []
    from vlp.sources.textbook import tesseract_command, tesseract_env

    tess_exe = tesseract_command()
    with doc:
        for page_idx in range(len(doc)):
            page = doc[page_idx]
            text = page.get_text("text") or ""
            devanagari = len(re.findall(r"[\u0900-\u097F]", text))
            damaged = len(_DAMAGED.findall(text))
            needs_ocr = devanagari < 20 or damaged > 2
            if needs_ocr and not tess_exe:
                ocr_incomplete = True
            elif needs_ocr and tess_exe:
                try:
                    pix = page.get_pixmap(dpi=150)
                    proc = subprocess.run(
                        [tess_exe, "stdin", "stdout", "-l", ocr_lang, "--psm", "6"],
                        input=pix.tobytes("png"), capture_output=True, timeout=120, check=False,
                        env=tesseract_env(),
                    )
                    if proc.returncode != 0:
                        ocr_incomplete = True
                    else:
                        ocr = proc.stdout.decode("utf-8", "replace")
                        if damaged > 2:
                            better = len(_DAMAGED.findall(ocr)) < damaged
                        else:
                            better = len(re.findall(r"[\u0900-\u097F]", ocr)) > devanagari
                        if better:
                            text = ocr
                except (OSError, subprocess.SubprocessError):
                    ocr_incomplete = True
            texts.append(text)
    if not ocr_incomplete:
        with contextlib.suppress(OSError):
            cache.write_text(json.dumps(texts, ensure_ascii=False), encoding="utf-8")
        _remember_pages(memory_key, texts)
    return list(texts)


def find_pages(texts: list[str], terms: tuple[str, ...]) -> list[int]:
    # OCR may insert shaping controls inside conjuncts. Normalize only the
    # candidate lookup, keeping the original evidence and word boundaries.
    joiners = str.maketrans("", "", "\u200c\u200d")
    needles = {term.translate(joiners) for term in terms} - {""}
    found: list[int] = []
    for number, text in enumerate(texts, 1):
        flat = " ".join(text.translate(joiners).split()) + " "
        if any(term in flat for term in needles):
            found.append(number)
    return found


def format_pages(pages: list[int]) -> str:
    return ", ".join(str(p) for p in pages) if pages else "MISSING"

