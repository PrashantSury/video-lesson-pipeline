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
from typing import Any

import yaml

from vlp.sources import _DAMAGED, FOLDERS, _clean, _ocr, init_tree
from vlp.util import sha256_file

FIELDS = ("exam", "class", "paper", "subject", "kind")
INBOX_IGNORED = {"readme.md", ".gitkeep", "desktop.ini", "thumbs.db"}
PDF_PAGES = 3
TEXT_BYTES = 8 * 1024

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# Built-in exam aliases (matched against file name + first pages). Keys are folder slugs.
KNOWN_EXAMS: dict[str, list[str]] = {
    "msce-scholarship": [r"\bmsce\b", r"\bscholarships?\b", r"शिष्यवृत्ती", r"परीक्षा\s*परिषद", r"\bpup\b", r"\bpss\b"],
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
    "intelligence": [r"\bit\b"],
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


def detect_subject(text: str, filename: str, tree: KnownTree) -> set[str]:
    found = {slug for slug, pats in KNOWN_SUBJECTS.items() if _hits(text, pats)}
    found |= {slug for slug, pats in FILENAME_ONLY_SUBJECTS.items() if _hits(filename, pats)}
    for slug in tree.subjects:
        alias = normalize(slug)
        if slug not in KNOWN_SUBJECTS and len(alias) >= 3 and re.search(r"\b" + re.escape(alias) + r"\b", text):
            found.add(slug)
    return found


_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4}


def detect_paper(text: str) -> set[str]:
    found: set[str] = set()
    for m in re.finditer(r"(?:paper|पेपर)\s*(\d{1,2}|iv|iii|ii|i)(?![\w])", text):
        tok = m.group(1)
        n = int(tok) if tok.isdigit() else _ROMAN.get(tok)
        if n:
            found.add(f"paper-{n}")
    return found


def detect_kind(text: str) -> str | None:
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
    det = Detection()
    det.exam = _resolve("exam", detect_exam(fname, tree), detect_exam(body, tree), det)
    det.klass = _resolve("class", detect_class(fname), detect_class(body), det)
    det.subject = _resolve("subject", detect_subject(fname, fname, tree), detect_subject(body, fname, tree), det)
    det.paper = _resolve("paper", detect_paper(fname), detect_paper(body), det)
    det.kind = detect_kind(fname) or detect_kind(body)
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


# ---------------------------------------------------------------- text extraction
def extract_text(path: Path, *, ocr: bool = False, ocr_lang: str = "eng") -> tuple[str, str]:
    """(text, note). PDFs: first PDF_PAGES pages (OCR fallback when asked); .txt/.md: first TEXT_BYTES."""
    suffix = path.suffix.lower()
    if suffix in (".txt", ".md"):
        with path.open("rb") as fh:
            return fh.read(TEXT_BYTES).decode("utf-8", "replace"), ""
    if suffix != ".pdf":
        return "", ""
    try:
        import pymupdf
    except ImportError:
        return "", "PyMuPDF not installed (pip install -e .[sources]); classified from the file name only"
    texts: list[str] = []
    try:
        with pymupdf.open(path) as doc:
            for i in range(min(PDF_PAGES, doc.page_count)):
                page = doc[i]
                text = _clean(page.get_text(sort=True))
                if ocr and (not text or _DAMAGED.search(text)):
                    try:
                        text = _ocr(page, ocr_lang)
                    except (RuntimeError, OSError) as exc:
                        return "\n".join(texts), f"OCR failed: {exc}"
                texts.append(text)
    except Exception as exc:  # damaged / encrypted PDF: fall back to the file name
        return "", f"could not read PDF ({type(exc).__name__}); classified from the file name only"
    joined = "\n".join(t for t in texts if t)
    note = "" if joined.strip() else "no text layer in the first pages (scanned?); try --ocr --ocr-lang mar"
    return joined, note


# ---------------------------------------------------------------- ingest
@dataclass
class Item:
    path: Path
    detection: Detection
    target: Path | None
    missing: list[str]
    action: str  # moved | copied | would-move | would-copy | duplicate | conflict | missing | error
    message: str = ""
    note: str = ""


@dataclass
class IngestResult:
    items: list[Item] = field(default_factory=list)
    indexed: list[Path] = field(default_factory=list)
    index_errors: list[str] = field(default_factory=list)


_SLUG_OK = re.compile(r"^[a-z0-9][a-z0-9\-]*$")


def normalize_override(name: str, value: str) -> str:
    v = normalize(value).replace(" ", "-")
    if name == "class" and v.isdigit():
        v = f"class-{v}"
    if name == "paper" and (v.isdigit() or v in _ROMAN):
        v = f"paper-{v if v.isdigit() else _ROMAN[v]}"
    aliases = {"answer-key": "answer-keys", "book": "books", "previous-paper": "previous-papers",
               "practice-paper": "practice-papers", "note": "notes", "math": "maths", "mathematics": "maths"}
    v = aliases.get(v, v)
    if not _SLUG_OK.match(v):
        raise ValueError(f"--{name} {value!r} is not a simple folder name (letters, digits, hyphens)")
    if name == "kind" and v not in FOLDERS:
        raise ValueError(f"--kind must be one of {', '.join(FOLDERS)}")
    return v


def inbox_files(inbox: Path) -> list[Path]:
    if not inbox.is_dir():
        return []
    return sorted(p for p in inbox.iterdir()
                  if p.is_file() and not p.name.startswith(".") and p.name.lower() not in INBOX_IGNORED)


def _override_command(path: Path, missing: list[str]) -> str:
    flags = " ".join(f"--{m} <{m}>" for m in missing)
    return f"vlp sources ingest {flags}"


def ingest(root: Path, *, inbox: Path | None = None, overrides: dict[str, str | None] | None = None,
           copy: bool = False, force: bool = False, index: bool = True, ocr: bool = False, ocr_lang: str = "eng",
           dry_run: bool = False) -> IngestResult:
    inbox = inbox or root / "inbox"
    overrides = {k: normalize_override(k, v) for k, v in (overrides or {}).items() if v}
    tree = KnownTree.load(root)
    result = IngestResult()
    touched: dict[Path, None] = {}

    for path in inbox_files(inbox):
        text, note = extract_text(path, ocr=ocr, ocr_lang=ocr_lang)
        det = classify(path.name, text, tree)
        for name, value in overrides.items():
            det.set(name, value)
            det.ambiguous.pop(name, None)
        if "paper" not in overrides:
            det.paper = det.paper or infer_paper(det, tree)
        missing = [f for f in FIELDS if det.get(f) is None]
        item = Item(path=path, detection=det, target=None, missing=missing, action="", note=note)
        result.items.append(item)
        if missing:
            item.action = "missing"
            parts = []
            for m in missing:
                cands = det.ambiguous.get(m)
                parts.append(f"{m} (ambiguous: {', '.join(cands)})" if cands else m)
            item.message = (f"could not detect: {', '.join(parts)}; left in inbox. "
                            f"File it with: {_override_command(path, missing)}")
            continue
        target = root / det.exam / det.klass / det.paper / det.subject / det.kind / path.name  # type: ignore[operator]
        item.target = target
        subject_dir = target.parent.parent
        if target.exists():
            if sha256_file(target) == sha256_file(path):
                item.action = "duplicate"
                item.message = "identical file already at destination; inbox copy left as is (delete it yourself if unneeded)"
                continue
            if not force:
                item.action = "conflict"
                item.message = "a DIFFERENT file with this name is already at destination; left in inbox (use --force to replace)"
                continue
        if dry_run:
            item.action = "would-copy" if copy else "would-move"
            continue
        _scaffold(root, det)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and force:
            target.unlink()
        if copy:
            shutil.copy2(path, target)
            item.action = "copied"
        else:
            shutil.move(str(path), str(target))
            item.action = "moved"
        touched[subject_dir] = None

    if index and not dry_run:
        from vlp.sources import build_index

        for subject_dir in touched:
            try:
                build_index(subject_dir, ocr=ocr, ocr_lang=ocr_lang)
                result.indexed.append(subject_dir)
            except Exception as exc:
                result.index_errors.append(f"{subject_dir}: {exc}")
    elif index and dry_run:
        planned = {i.target.parent.parent for i in result.items if i.action in ("would-move", "would-copy") and i.target}
        result.indexed = sorted(planned)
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
        if it.target is not None and it.action != "missing":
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
