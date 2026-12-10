"""The sources/ tree: reference material the user drops in, organised for any exam.

sources/<exam>/<class>/<paper>/<subject>/{syllabus,books,previous-papers,answer-keys,practice-papers,notes}
Only READMEs, .gitkeep files and *.yaml are committed; PDFs, extracted text, index.json and
web-research/ notes are gitignored (see .gitignore).

`vlp sources index` extracts text page by page from every PDF (PyMuPDF, optional extra
`pip install -e .[sources]`), with optional OCR through Tesseract for scanned pages, and optional
`regions.yaml` crops per PDF (generalising the old edition-specific textbook parser: you
describe the page regions for YOUR edition instead of the code hard-coding them).
"""

from __future__ import annotations

import re
import shutil
import subprocess
import unicodedata
from pathlib import Path
from typing import Any

import yaml

from vlp.util import atomic_write_json, atomic_write_text, now_iso, sha256_file

FOLDERS = {
    "syllabus": "Official syllabus PDFs or notes, with unit weights if published.",
    "books": "Textbook PDFs you own. Never committed.",
    "previous-papers": "Past papers named <year>-<set>-<medium>.pdf, e.g. 2026-A-marathi.pdf.",
    "answer-keys": "Official keys: <year>-<set>.pdf plus <year>-<set>.json (see `vlp sources key`).",
    "practice-papers": "Mock tests and worksheets.",
    "notes": "Teacher notes and your own summaries.",
}


def init_tree(root: Path, exam: str, klass: str, papers: list[str], subjects: list[str], *,
              exam_name: str = "", medium: str = "", dry_run: bool = False) -> list[Path]:
    created: list[Path] = []

    def put(path: Path, text: str) -> None:
        if not path.exists():
            created.append(path)
            if not dry_run:
                atomic_write_text(path, text)

    put(root / "README.md", SOURCES_README)
    put(root / exam / "exam.yaml", yaml.safe_dump({
        "name": exam_name or exam, "board": "", "medium": medium, "marking": "", "links": []},
        allow_unicode=True, sort_keys=False))
    put(root / exam / klass / "class.yaml", yaml.safe_dump({"papers": papers, "subjects": subjects},
                                                             allow_unicode=True, sort_keys=False))
    for paper in papers:
        put(root / exam / klass / paper / "paper.yaml", yaml.safe_dump({
            "subjects": {s: {"questions": "", "marks": "", "weight_percent": None} for s in subjects},
            "topics": {}}, allow_unicode=True, sort_keys=False))
        for subject in subjects:
            for folder, purpose in FOLDERS.items():
                put(root / exam / klass / paper / subject / folder / "README.md", f"# {folder}\n\n{purpose}\n")
    return created


def _clean(text: str) -> str:
    lines = (" ".join(line.split()) for line in text.splitlines())
    return unicodedata.normalize("NFC", "\n".join(ln for ln in lines if ln).strip())


def _ocr(page: Any, lang: str, clip: Any = None) -> str:
    if shutil.which("tesseract") is None:
        raise RuntimeError("Tesseract not found. Install it with the language data you need "
                           "(Windows: `winget install UB-Mannheim.TesseractOCR`; Ubuntu: `apt install tesseract-ocr "
                           "tesseract-ocr-mar`; macOS: `brew install tesseract tesseract-lang`).")
    pix = page.get_pixmap(dpi=300, clip=clip)
    r = subprocess.run(["tesseract", "stdin", "stdout", "-l", lang, "--psm", "6"], input=pix.tobytes("png"),
                       capture_output=True, check=True, timeout=300)
    return _clean(r.stdout.decode("utf-8", "replace"))


_DAMAGED = re.compile(r"[\ufffd\x00-\x08\x0e-\x1f]")


def extract_pdf(pdf: Path, *, ocr: bool = False, ocr_lang: str = "eng", regions: dict[str, Any] | None = None
                ) -> list[dict[str, Any]]:
    try:
        import pymupdf
    except ImportError as exc:
        raise RuntimeError("PDF indexing needs PyMuPDF: pip install -e .[sources]") from exc
    pages = []
    with pymupdf.open(pdf) as doc:
        spec = (regions or {}).get(pdf.name, {})
        offset = int(spec.get("page_offset", 0))
        wanted = {str(k): v for k, v in (spec.get("pages") or {}).items()}
        for number in range(1, doc.page_count + 1):
            printed = number - offset
            if wanted and str(printed) not in wanted:
                continue
            page = doc[number - 1]
            rects = wanted.get(str(printed))
            clips = [pymupdf.Rect(r) for r in rects] if rects else [None]
            texts = []
            for clip in clips:
                text = _clean(page.get_text(clip=clip, sort=True))
                if ocr and (not text or _DAMAGED.search(text)):
                    text = _ocr(page, ocr_lang, clip)
                texts.append(text)
            pages.append({"page": printed, "pdf_page": number, "text": "\n\n".join(t for t in texts if t)})
    return pages


QUESTION = re.compile(r"(?m)^\s*(?:Q\.?\s*)?(\d{1,3})[.)]\s+\S")


def build_index(subject_dir: Path, *, ocr: bool = False, ocr_lang: str = "eng") -> dict[str, Any]:
    regions_file = subject_dir / "regions.yaml"
    regions = yaml.safe_load(regions_file.read_text(encoding="utf-8")) if regions_file.is_file() else None
    docs = []
    for folder in FOLDERS:
        base = subject_dir / folder
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if path.suffix.lower() == ".pdf":
                pages = extract_pdf(path, ocr=ocr, ocr_lang=ocr_lang, regions=regions)
            elif path.suffix.lower() in (".txt", ".md") and path.name != "README.md":
                pages = [{"page": None, "text": _clean(path.read_text(encoding="utf-8"))}]
            else:
                continue
            doc: dict[str, Any] = {"path": str(path.relative_to(subject_dir)).replace("\\", "/"), "folder": folder,
                                   "sha256": sha256_file(path), "pages": pages}
            if folder in ("previous-papers", "practice-papers"):
                doc["questions"] = {q: p["page"] for p in pages for q in QUESTION.findall(p["text"])}
            docs.append(doc)
    keys = sorted(p.stem for p in (subject_dir / "answer-keys").glob("*.json")) if (subject_dir / "answer-keys").is_dir() else []
    index = {"built": now_iso(), "subject_dir": subject_dir.name, "documents": docs, "answer_keys": keys}
    atomic_write_json(subject_dir / "index.json", index)
    return index


SOURCES_README = """# sources/

Put your own reference material here. The folders are general for any exam, class, paper and subject:

```
sources/<exam>/<class>/<paper>/<subject>/
  syllabus/  books/  previous-papers/  answer-keys/  practice-papers/  notes/
```

Example: `sources/msce-scholarship/class-4/paper-2/english/previous-papers/2026-A-marathi.pdf`

* **Easiest:** drop PDFs/notes into `sources/inbox/` and run `vlp --dry-run sources ingest` to preview,
  then `vlp sources ingest`. It detects exam/class/paper/subject/kind from the file name and the first
  PDF pages, files each PDF and rebuilds `index.json`. Unclassified files stay in the inbox with the
  override to use (e.g. `vlp sources ingest --subject marathi --kind syllabus`). See `inbox/README.md`.
* **Fetch missing official material:** list the exam authority's catalog pages under `official_sources` in
  `sources/<exam>/exam.yaml` (schema: `sources/exam.example.yaml`), then preview with
  `vlp --dry-run sources fetch --exam msce-scholarship --class class-4 --medium marathi` (reads catalog pages only,
  downloads and writes nothing) and run it without `--dry-run` (add `--index` to index what was filed).
  Narrow with `--paper`, `--subject`, `--year 2026` (repeatable) and `--kind syllabus,answer-keys`. Existing local
  files are never refetched (LOCAL HIT); downloads are staged in `inbox/fetch-<run-id>/`, filed only when the
  exam/class/paper/subject/kind are clear (ambiguous or combined PDFs stay staged with a reason), never overwrite
  a different file without `--force`, and every item is logged in `<exam>/<class>/provenance.jsonl`. An
  interrupted run continues with `--resume <run-id>`. Only `authority: exam_authority` sources may file
  answer-key PDFs, and no key JSON is ever created: check the PDF, then use `vlp sources key`.
* Create folders with
  `vlp sources init --exam msce-scholarship --class class-4 --papers paper-1,paper-2 --subjects marathi,maths`.
* Build the searchable index with `vlp sources index <exam>/<class>/<paper>/<subject>`
  (add `--ocr --ocr-lang mar` for scanned PDFs).
* Record an official answer key with
  `vlp sources key <exam>/<class>/<paper>/<subject> --year 2026 --set A --answers "1:1 2:1 3:2 ..."`.
* `web-research/` notes are written by `vlp research` when your material doesn't cover a topic.

**Never committed:** PDFs, images, extracted text, `index.json`, `provenance.jsonl`, fetch `run.json`, answer-key JSON
and `web-research/`. Only README.md, .gitkeep and the config YAML (`exam.yaml`, `class.yaml`, `paper.yaml`,
`regions.yaml`, `*.example.yaml`) are tracked. Textbooks and papers are copyrighted:
reference them, don't redistribute them.
"""
