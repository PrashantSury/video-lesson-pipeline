"""`vlp sources ingest`: drop PDFs/notes into sources/inbox/ and let vlp file them.

Each file in the inbox is classified offline (no AI, no network) from its file name plus the text of
its first pages. Five fields decide where it goes:

    sources/<exam>/<class>/<paper>/<subject>/<kind>/<file>

* exam     msce-scholarship, balvaidnyanik, navodaya, nmms, olympiad, cbse, ncert, or any exam
           folder that already exists under sources/
* class    class-4, class-5, ...
* paper    paper-1, paper-2, ... (explicit, inferred for MSCE Scholarship from the subject, or from
           the existing paper.yaml files when only one paper owns the subject)
* subject  marathi, maths, english, intelligence, science, gk, or a subject folder that exists
* kind     syllabus, books, previous-papers, answer-keys, practice-papers, notes

Safety: `--dry-run` writes nothing; a file with a missing field stays in the inbox with a message
saying how to file it; an existing destination file is never overwritten unless it is byte-identical
(then the inbox copy is reported as a duplicate) or `--force` is given.
"""

from __future__ import annotations

import re
import shutil
import sys
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from vlp.sources import _DAMAGED, FOLDERS, _clean, _ocr, init_tree
from vlp.util import sha256_file

if TYPE_CHECKING:
    from vlp.source_catalog import SourceCatalog
    from vlp.source_destinations import Destination

FIELDS = ("exam", "class", "paper", "subject", "kind")
ALL_KINDS = (
    "syllabus",
    "books",
    "previous-papers",
    "answer-keys",
    "practice-papers",
    "practice-answers",
    "marking-schemes",
    "practical-guides",
    "model-solutions",
    "model-drawings",
    "educational-references",
    "notes",
)
INBOX_IGNORED = {"readme.md", ".gitkeep", "desktop.ini", "thumbs.db"}
PDF_PAGES = 3
TEXT_BYTES = 8 * 1024

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# Built-in exam aliases (matched against file name + first pages). Keys are folder slugs.
KNOWN_EXAMS: dict[str, list[str]] = {
    "msce-scholarship": [
        r"\bmsce\b", r"\bscholarships?\b", r"शिष्यवृत्ती", r"परीक्षा\s*परिषद",
        r"\bpup\b", r"\bpss\b", r"\bpse\b", r"\bups\b",
    ],
    "balvaidnyanik": [r"बालवैज्ञानिक", r"\bbal\s*vaidnyanik\b", r"\bhomi\s*bhabha\b"],
    "navodaya": [r"\bnavodaya\b", r"\bjnvst\b", r"\bjnv\b", r"नवोदय"],
    "nmms": [r"\bnmms\b", r"राष्ट्रीय\s*आर्थिक\s*दुर्बल"],
    "olympiad": [r"\bolympiads?\b", r"ऑलिम्पियाड"],
    "cbse": [r"\bcbse\b"],
    "ncert": [r"\bncert\b", r"एनसीईआरटी"],
}

CLASS_WORDS = {
    "पहिली": 1, "दुसरी": 2, "तिसरी": 3, "चौथी": 4, "पाचवी": 5, "सहावी": 6, "सातवी": 7, "आठवी": 8, "नववी": 9,
    "दहावी": 10,
}

KNOWN_SUBJECTS: dict[str, list[str]] = {
    "marathi": [r"\bmarathi\b", r"मराठी", r"प्रथम\s*भाषा"],
    "maths": [r"\bmath(?:s|ematics)?\b", r"गणित"],
    "english": [r"\benglish\b", r"इंग्रजी", r"तृतीय\s*भाषा"],
    "intelligence": [r"\bintelligence\b", r"\bmental\s*ability\b", r"बुद्धिमत्ता"],
    "science": [r"\bscience\b", r"विज्ञान"],
    "gk": [r"\bgk\b", r"\bgeneral\s*knowledge\b", r"सामान्य\s*ज्ञान"],
}
# Short abbreviations that are only trusted in the file name ("it" in running text is just a word).
FILENAME_ONLY_SUBJECTS: dict[str, list[str]] = {
    "intelligence": [r"\bit\b", r"\biq\b"],
}

_MEDIUM_PHRASE = re.compile(
    r"\b(?:other\s*than\s+)?(?:marathi|english|hindi|urdu|gujarati|kannada|telugu|semi\s*english)\s+medium\b"
    r"|(?:मराठी|इंग्रजी|हिंदी|उर्दू)\s*माध्यम"
)
_MEDIUM_MARKERS = {
    "marathi": "marathi", "मराठी": "marathi",
    "english": "english", "इंग्रजी": "english",
    "hindi": "hindi", "हिंदी": "hindi",
    "urdu": "urdu", "उर्दू": "urdu",
}

MSCE_PAPER_BY_SUBJECT = {"marathi": "paper-1", "maths": "paper-1", "english": "paper-2", "intelligence": "paper-2"}

# kind -> patterns. Order matters only for reporting; conflicts are resolved by KIND_PRIORITY.
KIND_PATTERNS: dict[str, list[str]] = {
    "answer-keys": [r"\banswer\s*keys?\b", r"उत्तर\s*सूची", r"उत्तरसूची", r"\banswer\s*sheets?\b", r"\bsolutions?\b",
                    r"\bkeys?\b"],
    "syllabus": [r"\bsyllabus\b", r"अभ्यासक्रम", r"घटकनिहाय", r"घटक\s*निहाय", r"भारांश", r"भारदंश", r"\bcurriculum\b"],
    "practice-papers": [r"\bpractice\b", r"\bmock\b", r"\bwork\s*sheets?\b", r"सराव", r"नमुना\s*प्रश्न\s*पत्रिका",
                        r"\bsample\s*(?:question\s*)?papers?\b", r"\btest\s*papers?\b"],
    "previous-papers": [r"\bprevious\b", r"\bpast\s*(?:year\s*)?(?:question\s*)?papers?\b", r"प्रश्न\s*पत्रिका",
                        r"\bquestion\s*papers?\b"],
    "books": [r"\btext\s*books?\b", r"\bbooks?\b", r"बालभारती", r"\bbalbharati\b", r"पाठ्य\s*पुस्तक", r"\bपुस्तक",
              r"\bguides?\b", r"\bdigest\b", r"मार्गदर्शिका"],
    "notes": [r"\bnotes?\b", r"\bsummary\b", r"टिपा", r"टिपण", r"नोट्स"],
}
KIND_PRIORITY = ["answer-keys", "syllabus", "practice-papers", "previous-papers", "books", "notes"]
_YEAR_AND_SET = (re.compile(r"\b20\d\d\b"), re.compile(r"\bset\s*[a-d]\b|\bpaper\b|संच|\b20\d\d\s+[a-d]\b"))


def normalize(text: str) -> str:
    """NFC, Devanagari digits -> ASCII digits, lower-case, separators (_, -, .) -> spaces."""
    text = unicodedata.normalize("NFC", text).translate(DEVANAGARI_DIGITS).lower()
    text = text.replace("इ.", "इ{DOT}")  # protect the "इ." abbreviation of इयत्ता
    text = re.sub(r"[_\-.]+", " ", text)
    text = text.replace("इ{DOT}", "इ.")
    return re.sub(r"\s+", " ", text).strip()


def _hits(text: str, patterns: list[str]) -> bool:
    return any(re.search(p, text) for p in patterns)


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (yaml.YAMLError, OSError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


@dataclass
class KnownTree:
    """Exam / paper / subject names already present under sources/ (read from folders and *.yaml)."""

    exams: dict[str, list[str]] = field(default_factory=dict)  # slug -> aliases
    papers_by_subject: dict[tuple[str, str, str], set[str]] = field(default_factory=dict)  # (exam, class, subject)
    subjects: set[str] = field(default_factory=set)

    @classmethod
    def load(cls, root: Path) -> KnownTree:
        tree = cls(exams={slug: list(pats) for slug, pats in KNOWN_EXAMS.items()})
        if not root.is_dir():
            return tree
        for exam_dir in sorted(p for p in root.iterdir()
                               if p.is_dir() and p.name not in ("inbox", "boards") and not p.name.startswith(".")):
            aliases = tree.exams.setdefault(exam_dir.name, [])
            for alias in (normalize(exam_dir.name), normalize(str(_read_yaml(exam_dir / "exam.yaml").get("name", "")))):
                if len(alias) >= 3:
                    pat = r"\b" + re.escape(alias) + r"\b"
                    if pat not in aliases:
                        aliases.append(pat)
            for class_dir in sorted(p for p in exam_dir.iterdir() if p.is_dir()):
                for paper_dir in sorted(p for p in class_dir.iterdir() if p.is_dir()):
                    subjects = _read_yaml(paper_dir / "paper.yaml").get("subjects")
                    names = set(subjects) if isinstance(subjects, dict) else set()
                    names |= {p.name for p in paper_dir.iterdir() if p.is_dir() and p.name != "web-research"}
                    for subject in names:
                        tree.subjects.add(subject)
                        tree.papers_by_subject.setdefault((exam_dir.name, class_dir.name, subject), set()).add(
                            paper_dir.name)
        return tree


def _pick(found: set[str]) -> tuple[str | None, list[str]]:
    """(value, candidates): a single match wins; several matches are reported as ambiguous."""
    if len(found) == 1:
        return next(iter(found)), []
    return None, sorted(found)


@dataclass
class Detection:
    exam: str | None = None
    klass: str | None = None
    paper: str | None = None
    subject: str | None = None
    kind: str | None = None
    ambiguous: dict[str, list[str]] = field(default_factory=dict)  # field -> candidates seen
    subjects: list[str] = field(default_factory=list)
    scope: str = "subject"
    medium: str | None = None
    year: int | None = None
    set_id: str | None = None
    version: str | None = None

    def get(self, name: str) -> str | None:
        return self.klass if name == "class" else getattr(self, name)

    def set(self, name: str, value: str | None) -> None:
        if name == "class":
            self.klass = value
        else:
            setattr(self, name, value)


def detect_exam(text: str, tree: KnownTree) -> set[str]:
    return {slug for slug, pats in tree.exams.items() if _hits(text, pats)}


def detect_class(text: str) -> set[str]:
    found: set[int] = set()
    for m in re.finditer(r"\b(?:class|std|standard|grade)\s*(\d{1,2})\b", text):
        found.add(int(m.group(1)))
    for m in re.finditer(r"\b(\d{1,2})\s*(?:th|st|nd|rd)\b", text):
        found.add(int(m.group(1)))
    # इयत्ता 4, इ. 4, इयत्ता 4 थी (इ. must have its dot, so इंग्रजी never matches)
    dev_class = r"(?:(?<![\w\u0900-\u097f])इयत्ता\s*\.?|(?<![\w\u0900-\u097f])इ\.)\s*(\d{1,2})"
    for m in re.finditer(dev_class + r"\s*(?:वी|थी|ली|री)?(?!\d)", text):
        found.add(int(m.group(1)))
    for word, n in CLASS_WORDS.items():
        if re.search(r"(?<![\w\u0900-\u097f])" + word + r"(?![\w\u0900-\u097f])", text):
            found.add(n)
    return {f"class-{n}" for n in found if 1 <= n <= 12}


def detect_medium(text: str) -> str | None:
    norm = normalize(text)
    if re.search(r"\bother\s*than\s+english\s+medium\b", norm):
        return None  # could be Marathi/Hindi/Urdu; wait for explicit language tag
    for marker, lang in _MEDIUM_MARKERS.items():
        if re.search(rf"(?<![\w\u0900-\u097f]){re.escape(marker)}(?:\s*(?:medium|माध्यम|i\b|ii\b))", norm):
            return lang
    return None


def detect_year(text: str) -> int | None:
    norm = normalize(text)
    yrs = {int(m.group(0)) for m in re.finditer(r"\b20\d{2}\b", norm)}
    if not yrs:
        short = re.findall(r"(?<![a-z0-9])(2\d)\s+[a-d](?![a-z0-9])", norm)
        yrs = {2000 + int(y) for y in short}
    return next(iter(yrs)) if len(yrs) == 1 else None


def detect_set(text: str) -> str | None:
    norm = normalize(text)
    sets = {
        m.group(1).upper()
        for m in re.finditer(r"(?:\bset|\bसंच|\b(?:20)?2\d)\s*([a-d])(?![a-z0-9])", norm)
    }
    return next(iter(sets)) if len(sets) == 1 else None


def detect_version(text: str) -> str | None:
    norm = normalize(text)
    if re.search(r"\bprovisional\b|तात्पुरती|प्राथमिक", norm):
        return "provisional"
    if re.search(r"\brevised\b|सुधारित", norm):
        return "revised"
    if re.search(r"\bfinal\b|अंतिम", norm):
        return "final"
    return None


def detect_subject(text: str, filename: str, tree: KnownTree, *, medium: str | None = None) -> set[str]:
    clean_text = _MEDIUM_PHRASE.sub(" ", text)
    clean_fn = _MEDIUM_PHRASE.sub(" ", filename)
    found = {slug for slug, pats in KNOWN_SUBJECTS.items() if _hits(clean_text, pats)}
    found |= {slug for slug, pats in FILENAME_ONLY_SUBJECTS.items() if _hits(clean_fn, pats)}
    if re.search(r"\b(?:fl|first\s+language)\b", clean_fn) or re.search(r"\bfirst\s+language\b", clean_text):
        found.add("english" if medium == "english" else "marathi")
    if re.search(r"\b(?:tl|third\s+language)\b", clean_fn) or re.search(r"\bthird\s+language\b", clean_text):
        found.add("english")
    for slug in tree.subjects:
        alias = normalize(slug)
        if slug not in KNOWN_SUBJECTS and len(alias) >= 3 and re.search(r"\b" + re.escape(alias) + r"\b", clean_text):
            found.add(slug)
    return found


_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4}


def detect_paper(text: str, *, filename_only: str = "") -> set[str]:
    found: set[str] = set()
    for m in re.finditer(r"(?:paper|पेपर)\s*(\d{1,2}|iv|iii|ii|i)(?![\w])", text):
        tok = m.group(1)
        n = int(tok) if tok.isdigit() else _ROMAN.get(tok)
        if n:
            found.add(f"paper-{n}")
    if filename_only:
        for m in re.finditer(r"(?<![a-z0-9])p\s*(\d{1,2})(?![a-z0-9])", filename_only):
            n = int(m.group(1))
            if 1 <= n <= 12:
                found.add(f"paper-{n}")
        for m in re.finditer(r"(?<![a-z0-9])(iv|iii|ii|i)\s*(?=(?:19|20)?2\d\b)", filename_only):
            n_opt = _ROMAN.get(m.group(1))
            if n_opt:
                found.add(f"paper-{n_opt}")
    return found


def detect_kind(text: str) -> str | None:
    for pattern, kind in (
        (r"\bmodel\s*drawings?\b", "model-drawings"),
        (r"\b(?:worked|model)\s*solutions?\b", "model-solutions"),
        (r"\bmarking\s*schemes?\b|\brubrics?\b", "marking-schemes"),
        (r"\bpractice\s*answers?\b", "practice-answers"),
    ):
        if re.search(pattern, text):
            return kind
    found = {kind for kind, pats in KIND_PATTERNS.items() if _hits(text, pats)}
    if _YEAR_AND_SET[0].search(text) and _YEAR_AND_SET[1].search(text):
        found.add("previous-papers")
    if "practice-papers" in found and "previous-papers" in found and _hits(
            text, [r"नमुना", r"\bsample\b", r"\bmock\b", r"\bpractice\b", r"सराव"]):
        found.discard("previous-papers")
    if "answer-keys" in found and found - {"answer-keys", "notes"} and not _hits(
            text, [r"\banswer", r"उत्तर\s*सूची", r"उत्तरसूची"]):
        found.discard("answer-keys")  # a bare "key" next to "question paper" is not an answer key
    for kind in KIND_PRIORITY:
        if kind in found:
            return kind
    return None


def _resolve(name: str, fname_found: set[str], text_found: set[str], det: Detection) -> str | None:
    """The file name wins; page text is only used when the file name says nothing."""
    value, cands = _pick(fname_found)
    if value is None and not cands:
        value, cands = _pick(text_found)
    if cands:
        det.ambiguous[name] = cands
    return value


def classify(filename: str, text: str, tree: KnownTree) -> Detection:
    fname = normalize(Path(filename).stem)
    body = normalize(text)
    combined = f"{fname} {body}".strip()
    det = Detection()
    det.medium = detect_medium(fname) or detect_medium(body)
    det.year = detect_year(fname) or detect_year(body)
    det.set_id = detect_set(fname) or detect_set(body)
    det.version = detect_version(fname) or detect_version(body)
    det.exam = _resolve("exam", detect_exam(fname, tree), detect_exam(body, tree), det)
    det.klass = _resolve("class", detect_class(fname), detect_class(body), det)
    det.subject = _resolve(
        "subject",
        detect_subject(fname, fname, tree, medium=det.medium),
        detect_subject(body, fname, tree, medium=det.medium),
        det,
    )
    det.paper = _resolve("paper", detect_paper(fname, filename_only=fname), detect_paper(body), det)
    det.kind = detect_kind(fname) or detect_kind(body)
    if det.kind is None and det.year and det.set_id and _hits(combined, [r"\bp\s*\d", r"\bpaper\b", r"प्रश्न"]):
        det.kind = "previous-papers"
    if det.subject:
        det.subjects = [det.subject]
    elif det.ambiguous.get("subject"):
        det.subjects = list(det.ambiguous["subject"])
    return det


def infer_paper(det: Detection, tree: KnownTree) -> str | None:
    if det.paper or not det.subject:
        return None
    if det.exam == "msce-scholarship" and det.subject in MSCE_PAPER_BY_SUBJECT:
        return MSCE_PAPER_BY_SUBJECT[det.subject]
    if det.exam and det.klass:
        papers = tree.papers_by_subject.get((det.exam, det.klass, det.subject), set())
        if len(papers) == 1:
            return next(iter(papers))
    return None


# ---------------------------------------------------------------- text extraction & inspection
def inspect_pdf(
    path: Path, *, ocr: bool = False, ocr_lang: str = "eng", filename: str | None = None
) -> tuple[str, str, int | None, str | None, bool, str | None]:
    """Extract text, note, page count, PDF title metadata and validation status."""
    suffix = Path(filename or path.name).suffix.lower()
    if suffix in (".txt", ".md"):
        with path.open("rb") as fh:
            return fh.read(TEXT_BYTES).decode("utf-8", "replace"), "", None, None, True, None
    if suffix != ".pdf":
        return "", "", None, None, True, None
    try:
        if not path.is_file() or path.stat().st_size < 8:
            return "", "", None, None, False, "The file is not a readable PDF."
        with path.open("rb") as fh:
            if fh.read(5) != b"%PDF-":
                return "", "", None, None, False, "The file does not start with a PDF signature."
    except OSError as exc:
        return "", "", None, None, False, f"The PDF could not be read ({type(exc).__name__})."
    try:
        import pymupdf
    except ImportError:
        return "", "PyMuPDF not installed (pip install -e .[sources]); classified from the file name only", None, None, True, None
    texts: list[str] = []
    pages: int | None = None
    title: str | None = None
    try:
        with pymupdf.open(path, filetype="pdf") as doc:
            if doc.needs_pass:
                return "", "", None, None, False, "Password-protected PDFs are not supported."
            pages = int(doc.page_count)
            if pages < 1:
                return "", "", 0, None, False, "The PDF has no pages."
            meta = doc.metadata or {}
            raw_title = " ".join(str(meta.get(k) or "") for k in ("title", "subject", "keywords")).strip()
            title = _clean(raw_title) or None
            for i in range(min(PDF_PAGES, pages)):
                page = doc[i]
                text = _clean(page.get_text(sort=True))
                if ocr and (not text or _DAMAGED.search(text)):
                    try:
                        text = _ocr(page, ocr_lang)
                    except (RuntimeError, OSError) as exc:
                        return "\n".join(texts), f"OCR failed: {exc}", pages, title, True, None
                texts.append(text)
    except Exception as exc:
        return "", "", None, None, False, f"The PDF could not be opened ({type(exc).__name__})."
    joined = "\n".join(t for t in texts if t)
    note = "" if joined.strip() else "no text layer in the first pages (scanned?); try --ocr --ocr-lang mar"
    return joined, note, pages, title, True, None


def extract_text(path: Path, *, ocr: bool = False, ocr_lang: str = "eng") -> tuple[str, str]:
    """(text, note). PDFs: first PDF_PAGES pages (OCR fallback when asked); .txt/.md: first TEXT_BYTES."""
    joined, note, _pages, _title, valid, err = inspect_pdf(path, ocr=ocr, ocr_lang=ocr_lang)
    if not valid:
        return "", f"could not read PDF ({err}); classified from the file name only"
    return joined, note


# ---------------------------------------------------------------- ingest & preview
@dataclass
class Item:
    path: Path
    detection: Detection
    target: Path | None
    missing: list[str]
    action: str  # moved | copied | would-move | would-copy | duplicate | conflict | missing | invalid | error
    message: str = ""
    note: str = ""
    source_id: str = ""


@dataclass
class IngestPreview:
    path: Path
    filename: str
    detection: Detection
    valid_pdf: bool
    validation_error: str | None
    config_valid: bool
    config_errors: list[str]
    warnings: list[str]
    missing: list[str]
    proposed_path: str | None
    planned: Destination | None
    duplicate_of: str | None
    duplicate_source_id: str
    conflict: bool
    sha256: str
    size: int
    pages: int | None
    pdf_title: str | None
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "filename": self.filename,
            "valid_pdf": self.valid_pdf,
            "validation_error": self.validation_error,
            "config_valid": self.config_valid,
            "config_errors": self.config_errors,
            "warnings": self.warnings,
            "missing": self.missing,
            "ambiguous": self.detection.ambiguous,
            "classification": {
                "exam": self.detection.exam,
                "class": self.detection.klass,
                "paper": self.detection.paper,
                "subject": self.detection.subject,
                "subjects": self.detection.subjects,
                "kind": self.detection.kind,
                "scope": self.detection.scope,
                "medium": self.detection.medium,
                "year": self.detection.year,
                "set_id": self.detection.set_id,
                "version": self.detection.version,
            },
            "proposed_path": self.proposed_path,
            "duplicate_of": self.duplicate_of,
            "duplicate_source_id": self.duplicate_source_id,
            "conflict": self.conflict,
            "sha256": self.sha256,
            "size": self.size,
            "pages": self.pages,
            "pdf_title": self.pdf_title,
            "note": self.note,
        }


@dataclass
class IngestResult:
    items: list[Item] = field(default_factory=list)
    indexed: list[Path] = field(default_factory=list)
    index_errors: list[str] = field(default_factory=list)


_SLUG_OK = re.compile(r"^[a-z0-9][a-z0-9\-]*$")


def normalize_override(name: str, value: str) -> str:
    if name == "year":
        v = str(value).strip()
        if not re.fullmatch(r"20\d{2}", v):
            raise ValueError(f"--year {value!r} must be a four-digit year (20xx)")
        return v
    if name in {"set_id", "set"}:
        v = str(value).strip().upper()
        if v not in {"A", "B", "C", "D"}:
            raise ValueError(f"--set {value!r} must be A, B, C or D")
        return v
    if name == "scope":
        v = str(value).strip().lower()
        if v not in {"subject", "paper", "board"}:
            raise ValueError(f"--scope {value!r} must be subject, paper or board")
        return v
    v = normalize(value).replace(" ", "-")
    if name == "class" and v.isdigit():
        v = f"class-{v}"
    if name == "paper" and (v.isdigit() or v in _ROMAN):
        v = f"paper-{v if v.isdigit() else _ROMAN[v]}"
    aliases = {
        "answer-key": "answer-keys",
        "book": "books",
        "textbook": "books",
        "previous-paper": "previous-papers",
        "practice-paper": "practice-papers",
        "practice-answer": "practice-answers",
        "marking-scheme": "marking-schemes",
        "note": "notes",
        "math": "maths",
        "mathematics": "maths",
    }
    v = aliases.get(v, v)
    if not _SLUG_OK.match(v):
        raise ValueError(f"--{name} {value!r} is not a simple folder name (letters, digits, hyphens)")
    if name == "kind" and v not in ALL_KINDS:
        raise ValueError(f"--kind must be one of {', '.join(ALL_KINDS)}")
    return v


def inbox_files(inbox: Path) -> list[Path]:
    if not inbox.is_dir():
        return []
    return sorted(p for p in inbox.iterdir()
                  if p.is_file() and not p.name.startswith(".") and p.name.lower() not in INBOX_IGNORED)


def _override_command(path: Path, missing: list[str]) -> str:
    flags = " ".join(f"--{m} <{m}>" for m in missing)
    return f"vlp sources ingest {flags}"


def _load_level_optional(root: Path, exam: str | None, klass: str | None) -> Any | None:
    if not exam or not klass:
        return None
    from vlp.config import ConfigError
    from vlp.exam_registry import RegistryError, load_level

    try:
        return load_level(root, exam, klass)
    except (ConfigError, RegistryError, OSError):
        return None


def _resolve_board_target(
    root: Path,
    det: Detection,
    filename: str,
    digest: str,
) -> Destination | None:
    if det.kind != "books" or not det.exam or not det.klass or not det.subject:
        return None
    from vlp import boards
    from vlp.config import ConfigError
    from vlp.source_destinations import board_book

    try:
        dirs = boards.resolve_exam_book_sources(root, det.exam, det.klass, subject=det.subject, medium=det.medium)
    except (ConfigError, OSError, ValueError):
        dirs = []
    if len(dirs) == 1:
        broot = boards.boards_root(root)
        try:
            rel_parts = dirs[0].relative_to(broot).parts
        except ValueError:
            rel_parts = ()
        if len(rel_parts) == 4:
            board, level_id, medium_id, subject_id = rel_parts
            return board_book(root, board, level_id, medium_id, subject_id, filename, digest=digest)

    try:
        entries, exam_medium = boards.read_exam_book_sources(root, det.exam)
        want_cls = boards.normalize_class(det.klass)
        want_subj = boards.canonical_subject(det.subject)
    except (ConfigError, OSError, ValueError):
        return None
    candidates: set[tuple[str, str, str, str]] = set()
    for entry in entries:
        classes = [boards.normalize_class(c) for c in (entry["class"] or [want_cls])] if entry["class"] != ["*"] else [want_cls]
        if want_cls not in classes:
            continue
        book_classes = (
            [boards.normalize_class(c) for c in entry["book_class"]]
            if entry["book_class"]
            else [want_cls]
        )
        mediums = entry["medium"] or ([exam_medium] if exam_medium else [])
        want_med = det.medium or exam_medium
        if not mediums or (want_med and want_med not in mediums and "*" not in mediums):
            continue
        resolved_med = want_med or mediums[0]
        mapped_subjs = entry["subject_map"].get(want_subj) or (
            [want_subj] if (not entry["subject"] or "*" in entry["subject"] or want_subj in entry["subject"]) else []
        )
        for bcls in book_classes:
            for bsubj in mapped_subjs:
                candidates.add((entry["board"], bcls, resolved_med, bsubj))
    if len(candidates) != 1:
        return None
    board, level_id, medium_id, subject_id = next(iter(candidates))
    return board_book(root, board, level_id, medium_id, subject_id, filename, digest=digest)


def inspect_source(
    path: Path,
    root: Path,
    *,
    overrides: dict[str, Any] | None = None,
    catalog: SourceCatalog | None = None,
    original_name: str | None = None,
    ocr: bool = False,
    ocr_lang: str = "eng",
) -> IngestPreview:
    """Validate, inspect, classify and plan a destination without modifying sources/."""
    from vlp.config import ConfigError
    from vlp.exam_registry import RegistryError
    from vlp.source_destinations import Destination, resolve_destination, validate_relative_path

    filename = original_name or path.name
    size = path.stat().st_size if path.is_file() else 0
    digest = sha256_file(path) if path.is_file() else ""
    text, note, pages, pdf_title, valid_pdf, validation_error = inspect_pdf(
        path, ocr=ocr, ocr_lang=ocr_lang, filename=filename
    )
    warnings: list[str] = [note] if note else []
    det = classify(filename, f"{pdf_title or ''}\n{text}", KnownTree.load(root))

    ov = dict(overrides or {})
    explicit_subjects = ov.pop("subjects", None)
    for field_name in ("exam", "class", "paper", "subject", "kind", "scope", "medium", "version"):
        raw = ov.get(field_name)
        if raw:
            val = normalize_override(field_name, str(raw))
            det.set(field_name, val)
            det.ambiguous.pop(field_name, None)
    if ov.get("year") not in (None, ""):
        det.year = int(normalize_override("year", str(ov["year"])))
    if ov.get("set_id"):
        det.set_id = normalize_override("set_id", str(ov["set_id"]))
    if isinstance(explicit_subjects, (list, tuple)):
        cleaned = [normalize_override("subject", str(s)) for s in explicit_subjects if str(s).strip()]
        if cleaned:
            det.subjects = cleaned
            det.ambiguous.pop("subject", None)
            if len(cleaned) == 1:
                det.subject = cleaned[0]
            else:
                det.subject = None
                det.scope = "paper"

    if not valid_pdf:
        return IngestPreview(
            path=path, filename=filename, detection=det, valid_pdf=False,
            validation_error=validation_error, config_valid=False, config_errors=[],
            warnings=warnings, missing=[], proposed_path=None, planned=None,
            duplicate_of=None, duplicate_source_id="", conflict=False,
            sha256=digest, size=size, pages=pages, pdf_title=pdf_title, note=note,
        )

    tree = KnownTree.load(root)
    if "paper" not in ov:
        det.paper = det.paper or infer_paper(det, tree)

    level = _load_level_optional(root, det.exam, det.klass)
    config_errors: list[str] = []

    # Combined paper resolution only when configured Level maps candidate subjects cleanly to one paper.
    if level is not None:
        cands = det.subjects or det.ambiguous.get("subject", [])
        if det.scope == "paper" or (det.subject is None and len(cands) >= 2):
            if det.paper:
                try:
                    pdef = level.resolve(det.paper)
                except RegistryError as exc:
                    config_errors.append(str(exc))
                else:
                    if cands and not (set(cands) <= set(pdef.subjects)):
                        config_errors.append(f"paper {pdef.id} does not include subjects {cands}")
                    else:
                        det.scope = "paper"
                        det.subjects = sorted(cands) if cands else list(pdef.subjects)
                        det.subject = None
                        det.ambiguous.pop("subject", None)
            elif len(cands) >= 2:
                matching = [p for p in level.papers if set(cands) <= set(p.subjects)]
                if len(matching) == 1:
                    det.paper = matching[0].id
                    det.scope = "paper"
                    det.subjects = sorted(cands)
                    det.ambiguous.pop("subject", None)

    missing: list[str] = []
    if det.kind == "books" and det.scope == "board":
        missing = [n for n, v in (("exam", det.exam), ("class", det.klass), ("subject", det.subject)) if not v]
    elif det.scope == "paper":
        missing = [n for n, v in (("exam", det.exam), ("class", det.klass), ("paper", det.paper), ("kind", det.kind)) if not v]
        if not det.subjects:
            missing.append("subject")
    else:
        missing = [f for f in FIELDS if det.get(f) is None]

    # Check shared board textbook routing before regular exam-tree checks when kind == books.
    planned: Destination | None = None
    if not missing and not config_errors and det.kind == "books" and det.scope in {"subject", "board"}:
        planned = _resolve_board_target(root, det, filename, digest)
        if planned is not None:
            det.scope = "board"
            if not det.medium and len(planned.relative_path.parts) >= 4:
                det.medium = planned.relative_path.parts[3]
        elif det.scope == "board":
            # Direct board target via exam book_sources without exact medium match? try explicit board validation.
            config_errors.append("no matching board_book configuration found for this exam/class/subject")

    if planned is None and not missing and not config_errors:
        if level is not None:
            try:
                pdef = level.resolve(det.paper) if det.paper else None
                if pdef is not None:
                    use_resolver = det.scope == "paper" or det.version is not None or det.kind not in FOLDERS
                    if use_resolver:
                        planned = resolve_destination(
                            root, level, det.kind or "", filename,
                            scope=det.scope, stage=pdef.stage, paper=pdef.id,
                            subjects=tuple(det.subjects or ([det.subject] if det.subject else ())),
                            year=det.year if det.scope == "paper" else None,
                            medium=det.medium if det.scope == "paper" and level.medium else None,
                            set_id=det.set_id if det.scope == "paper" or det.version else None,
                            version=det.version, digest=digest,
                        )
                    else:
                        # Legacy flat path validation + construction
                        planned = resolve_destination(
                            root, level, det.kind or "", filename,
                            scope="subject", stage=pdef.stage, paper=pdef.id,
                            subjects=(det.subject,) if det.subject else (),
                            digest=digest,
                        )
            except (ValueError, RegistryError, ConfigError) as exc:
                config_errors.append(str(exc))

        if planned is None and not config_errors and det.exam and det.klass and det.paper and det.subject and det.kind:
            rel = Path(det.exam) / det.klass / det.paper / det.subject / det.kind / filename
            try:
                validate_relative_path(root, rel)
                planned = Destination(
                    relative_path=rel,
                    original_filename=filename,
                    subjects=(det.subject,),
                    status="duplicate" if (root / rel).is_file() and sha256_file(root / rel) == digest else (
                        "conflict" if (root / rel).is_file() else "new"
                    ),
                )
            except (ValueError, ConfigError) as exc:
                config_errors.append(str(exc))

    dup_of: str | None = None
    dup_id = ""
    if catalog is not None and digest:
        existing = catalog.get_by_sha256(digest)
        if existing is not None and (root / existing["relative_path"]).is_file():
            dup_of = existing["relative_path"]
            dup_id = existing["source_id"]

    conflict = False
    if planned is not None and dup_of is None:
        dest = root / planned.relative_path
        if dest.is_file():
            if sha256_file(dest) == digest:
                dup_of = planned.relative_path.as_posix()
            else:
                conflict = True

    return IngestPreview(
        path=path,
        filename=filename,
        detection=det,
        valid_pdf=True,
        validation_error=None,
        config_valid=not config_errors,
        config_errors=config_errors,
        warnings=warnings,
        missing=missing,
        proposed_path=planned.relative_path.as_posix() if planned is not None else None,
        planned=planned,
        duplicate_of=dup_of,
        duplicate_source_id=dup_id,
        conflict=conflict,
        sha256=digest,
        size=size,
        pages=pages,
        pdf_title=pdf_title,
        note=note,
    )


def _preview_scope_specs(preview: IngestPreview) -> tuple[Any, list[Any]]:
    from vlp.source_catalog import ScopeSpec

    det = preview.detection
    subjs = det.subjects or ([det.subject] if det.subject else [None])  # type: ignore[list-item]
    primary = ScopeSpec(
        scope=det.scope,
        resource_type=det.kind or "",
        exam=det.exam,
        level=det.klass,
        paper=det.paper if det.scope != "board" else None,
        subject=subjs[0] if len(subjs) == 1 else None,
        medium=det.medium,
        exam_year=det.year,
        set_id=det.set_id,
        version=det.version,
    )
    extras = [
        ScopeSpec(
            scope=det.scope,
            resource_type=det.kind or "",
            exam=det.exam,
            level=det.klass,
            paper=det.paper if det.scope != "board" else None,
            subject=subj,
            medium=det.medium,
            exam_year=det.year,
            set_id=det.set_id,
            version=det.version,
        )
        for subj in subjs if subj is not None
    ]
    return primary, extras


def ingest(
    root: Path,
    *,
    inbox: Path | None = None,
    overrides: dict[str, Any] | None = None,
    copy: bool = False,
    force: bool = False,
    index: bool = True,
    ocr: bool = False,
    ocr_lang: str = "eng",
    dry_run: bool = False,
    catalog: SourceCatalog | None = None,
    ingestion_method: str = "cli_ingest",
    source_authority: str = "user_upload",
    channel_ref: str = "",
) -> IngestResult:
    inbox = inbox or root / "inbox"
    clean_ov: dict[str, Any] = {}
    for k, v in (overrides or {}).items():
        if v is None or v == "":
            continue
        if k == "subjects" and isinstance(v, (list, tuple)):
            clean_ov[k] = [normalize_override("subject", str(s)) for s in v if str(s).strip()]
        else:
            clean_ov[k] = normalize_override(k, str(v))
    if catalog is not None and not dry_run:
        catalog.reconcile()
    result = IngestResult()
    touched: dict[Path, list[str]] = {}

    for path in inbox_files(inbox):
        preview = inspect_source(path, root, overrides=clean_ov, catalog=catalog, ocr=ocr, ocr_lang=ocr_lang)
        det = preview.detection
        target = (root / preview.planned.relative_path) if preview.planned is not None else None
        item = Item(path=path, detection=det, target=target, missing=preview.missing, action="", note=preview.note)
        result.items.append(item)
        if not preview.valid_pdf:
            item.action = "invalid"
            item.message = preview.validation_error or "invalid PDF"
            continue
        if preview.missing:
            item.action = "missing"
            parts = []
            for m in preview.missing:
                cands = det.ambiguous.get(m)
                parts.append(f"{m} (ambiguous: {', '.join(cands)})" if cands else m)
            item.message = (f"could not detect: {', '.join(parts)}; left in inbox. "
                            f"File it with: {_override_command(path, preview.missing)}")
            continue
        if not preview.config_valid or preview.planned is None or target is None:
            item.action = "missing"
            item.message = "; ".join(preview.config_errors) or "destination could not be resolved"
            continue
        subject_dir = (
            root / det.exam / det.klass / det.paper / det.subject  # type: ignore[operator]
            if det.scope == "subject" and det.exam and det.klass and det.paper and det.subject
            else None
        )
        if preview.duplicate_of is not None:
            item.action = "duplicate"
            item.target = root / preview.duplicate_of
            item.message = f"identical file already at {preview.duplicate_of}; inbox copy left as is"
            if catalog is not None and not dry_run:
                from vlp.source_catalog import ProvenanceInput

                primary, extras = _preview_scope_specs(preview)
                reg = catalog.register_existing(
                    preview.duplicate_of,
                    original_filename=path.name,
                    primary_scope=primary,
                    scopes=extras,
                    provenance=ProvenanceInput(
                        ingestion_method=ingestion_method,
                        source_authority=source_authority,
                        channel_ref=channel_ref,
                        decision="duplicate",
                        reason=f"identical to existing {Path(preview.duplicate_of).name}",
                    ),
                )
                item.source_id = reg.source_id
            continue
        if preview.conflict and not force:
            item.action = "conflict"
            item.message = "a DIFFERENT file with this name is already at destination; left in inbox (use --force to replace)"
            continue
        if dry_run:
            item.action = "would-copy" if copy else "would-move"
            continue
        if det.scope == "subject" and det.kind in FOLDERS:
            _scaffold(root, det)
        if catalog is not None and not force:
            from vlp.source_catalog import CatalogConflict, ProvenanceInput

            primary, extras = _preview_scope_specs(preview)
            try:
                res = catalog.promote_and_register(
                    path,
                    preview.planned,
                    original_filename=path.name,
                    primary_scope=primary,
                    scopes=extras,
                    provenance=ProvenanceInput(
                        ingestion_method=ingestion_method,
                        source_authority=source_authority,
                        channel_ref=channel_ref,
                        decision="filed",
                    ),
                    verification_status="unverified",
                    keep_staged=copy,
                )
            except CatalogConflict as exc:
                item.action = "conflict"
                item.message = str(exc)
                continue
            item.source_id = res.source_id
            item.target = root / res.relative_path
            item.action = "duplicate" if res.outcome == "duplicate" else ("copied" if copy else "moved")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() and force:
                target.unlink()
            if copy:
                shutil.copy2(path, target)
                item.action = "copied"
            else:
                shutil.move(str(path), str(target))
                item.action = "moved"
        if item.action in ("copied", "moved") and subject_dir is not None:
            touched.setdefault(subject_dir, [])
            if item.source_id:
                touched[subject_dir].append(item.source_id)

    if index and not dry_run:
        from vlp.sources import build_index

        for sdir, sids in touched.items():
            try:
                build_index(sdir, ocr=ocr, ocr_lang=ocr_lang)
                result.indexed.append(sdir)
                if catalog is not None:
                    for sid in sids:
                        catalog.update_status(sid, indexing_status="indexed")
            except Exception as exc:
                result.index_errors.append(f"{sdir}: {exc}")
                if catalog is not None:
                    for sid in sids:
                        catalog.update_status(sid, indexing_status="failed")
    elif index and dry_run:
        planned_dirs = {
            i.target.parent.parent
            for i in result.items
            if i.action in ("would-move", "would-copy") and i.target and i.detection.scope == "subject"
        }
        result.indexed = sorted(planned_dirs)
    return result


def _scaffold(root: Path, det: Detection) -> None:
    init_tree(root, det.exam, det.klass, [det.paper], [det.subject])  # type: ignore[list-item]


# ---------------------------------------------------------------- output
def say(text: str, out: Any = None) -> None:
    """print() that never crashes on a console whose encoding (e.g. Windows cp1252) can't show a character."""
    out = out or sys.stdout
    enc = getattr(out, "encoding", None) or "ascii"
    print(text.encode(enc, errors="replace").decode(enc, errors="replace"), file=out)


def _rel(path: Path, base: Path) -> str:
    try:
        return str(Path("sources") / path.relative_to(base)).replace("\\", "/")
    except ValueError:
        return str(path)


def report(result: IngestResult, root: Path, *, dry_run: bool, printer: Callable[[str], None] = say) -> None:
    if not result.items:
        printer("sources/inbox/ has no files to ingest (drop PDFs there, then run `vlp sources ingest`)")
        return
    if dry_run:
        printer("DRY RUN: nothing will be moved, copied or indexed")
    counts: dict[str, int] = {}
    for it in result.items:
        counts[it.action] = counts.get(it.action, 0) + 1
        name = it.path.name
        if it.target is not None and it.action not in {"missing", "invalid"}:
            line = f"{it.action:<11} {name}  ->  {_rel(it.target, root)}"
        else:
            line = f"{it.action:<11} {name}"
        printer(line)
        if it.message:
            printer(f"            {it.message}")
        if it.note:
            printer(f"            note: {it.note}")
    for subject_dir in result.indexed:
        printer(f"{'would index' if dry_run else 'indexed':<11} {_rel(subject_dir, root)}/index.json")
    for err in result.index_errors:
        printer(f"index error: {err}")
    summary = ", ".join(f"{n} {a}" for a, n in sorted(counts.items()))
    printer(f"summary: {summary}")


INBOX_README = """# sources/inbox/

Drop any syllabus, textbook, past paper, answer key, practice paper or notes file (PDF, .txt, .md)
here, then run from the project folder:

```powershell
vlp --dry-run sources ingest     # preview: shows where every file would go, changes nothing
vlp sources ingest               # move each file into sources/<exam>/<class>/<paper>/<subject>/<kind>/ and index it
```

`vlp` reads the file name and the first 3 PDF pages (English and Marathi) to detect the exam, class,
paper, subject and kind. For scanned PDFs add `--ocr --ocr-lang mar`.

* A file it cannot classify stays here; the message lists the missing field(s) and the override, e.g.
  `vlp sources ingest --subject marathi --kind syllabus`.
* Overrides for one run: `--exam`, `--class`, `--paper`, `--subject`, `--kind`.
* `--copy` keeps the original here; `--force` replaces a different file with the same name;
  `--no-index` skips rebuilding `index.json`; `--inbox DIR` reads another drop folder.

Everything dropped here is gitignored; only this README is committed.
"""
