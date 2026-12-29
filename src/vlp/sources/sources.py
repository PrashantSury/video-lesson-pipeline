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
    from vlp.sources.textbook import tesseract_command, tesseract_env

    cmd = tesseract_command()
    if cmd is None:
        raise RuntimeError("Tesseract not found. Install it with the language data you need "
                           "(Windows: `winget install UB-Mannheim.TesseractOCR`; Ubuntu: `apt install tesseract-ocr "
                           "tesseract-ocr-mar`; macOS: `brew install tesseract tesseract-lang`).")
    pix = page.get_pixmap(dpi=300, clip=clip)
    r = subprocess.run([cmd, "stdin", "stdout", "-l", lang, "--psm", "6"], input=pix.tobytes("png"),
                       capture_output=True, check=True, timeout=300, env=tesseract_env())
    return _clean(r.stdout.decode("utf-8", "replace"))


_DAMAGED = re.compile(r"[\ufffd\x00-\x08\x0e-\x1f]")


def extract_pdf(pdf: Path, *, ocr: bool = False, ocr_lang: str = "eng", regions: dict[str, Any] | None = None,
                owner: Path | None = None) -> list[dict[str, Any]]:
    from vlp.sources.page_extraction import extract

    base = owner or pdf.parent
    rules = regions or {}
    spec = rules.get(pdf.relative_to(base).as_posix(), rules.get(pdf.name, {}))
    return extract(pdf, base, spec, ocr, ocr_lang)


def index_home(root: Path, path: Path) -> Path:
    """Index a physical PDF once, including paper-level and versioned destinations."""
    from vlp.sources.source_destinations import SUBJECT_KINDS

    parts = path.relative_to(root).parts
    if not parts or ".." in parts:
        raise ValueError("Invalid index destination")
    if parts[0] == "boards":
        return path.parent
    for i in range(len(parts) - 2, 0, -1):
        if parts[i] in SUBJECT_KINDS:
            return root.joinpath(*parts[:i])
    raise ValueError(f"Unknown resource folder for {path.name}")


def build_index(subject_dir: Path, *, ocr: bool = False, ocr_lang: str = "eng",
                flat: bool = False) -> dict[str, Any]:
    from filelock import FileLock

    from vlp.sources.source_destinations import validate_relative_path

    subject_dir.mkdir(parents=True, exist_ok=True)
    with FileLock(str(validate_relative_path(subject_dir, ".vlp-index.lock")), timeout=30):
        return _build_index(subject_dir, ocr, ocr_lang, flat)


def _build_index(subject_dir: Path, ocr: bool, ocr_lang: str, flat: bool) -> dict[str, Any]:
    from vlp.sources.page_extraction import questions
    from vlp.sources.source_destinations import SUBJECT_KINDS, validate_relative_path

    regions_file = validate_relative_path(subject_dir, "regions.yaml")
    regions = yaml.safe_load(regions_file.read_text(encoding="utf-8")) if regions_file.is_file() else None
    docs = []
    folders = ["books"] if flat else [*FOLDERS, *sorted(SUBJECT_KINDS.difference(FOLDERS))]
    for folder in folders:
        base = subject_dir if flat else subject_dir / folder
        if not base.is_dir() or base.is_symlink():
            continue
        for path in sorted(base.iterdir() if flat else base.rglob("*")):
            suffix = path.suffix.lower()
            if not path.is_file() or not (suffix == ".pdf" or (
                    not flat and suffix in (".txt", ".md") and path.name != "README.md")):
                continue
            rel = path.relative_to(subject_dir).as_posix()
            validate_relative_path(subject_dir, rel)
            digest = sha256_file(path)
            if suffix == ".pdf":
                if flat and not regions:
                    pages = extract_pdf(path, ocr=ocr, ocr_lang=ocr_lang)
                else:
                    pages = extract_pdf(path, ocr=ocr, ocr_lang=ocr_lang, regions=regions, owner=subject_dir)
            else:
                pages = [{"page": None, "text": _clean(path.read_text(encoding="utf-8"))}]
            doc: dict[str, Any] = {"path": rel, "folder": folder, "sha256": digest, "pages": pages}
            doc["extraction_version"] = 1
            doc["review_pages"] = sum(bool(p.get("needs_review")) for p in pages)
            if folder in ("previous-papers", "practice-papers"):
                records = questions(pages)
                doc["question_records"] = records
                doc["questions"] = {q["number"]: q["page"] for q in records}
            docs.append(doc)
    keys = sorted(p.stem for p in (subject_dir / "answer-keys").glob("*.json")) if not flat else []
    for doc in docs:
        if sha256_file(validate_relative_path(subject_dir, doc["path"])) != doc["sha256"]:
            raise ValueError(f"Source changed during indexing: {doc['path']}")
    index = {"built": now_iso(), "subject_dir": subject_dir.name, "documents": docs, "answer_keys": keys}
    atomic_write_json(validate_relative_path(subject_dir, "index.json"), index)
    return index


def index_filed(root: Path, files: list[tuple[Path, str | None]], result: Any, catalog: Any,
                *, ocr: bool, ocr_lang: str) -> None:
    groups: dict[Path, list[tuple[Path, str | None]]] = {}
    for path, sid in files:
        try:
            groups.setdefault(index_home(root, path), []).append((path, sid))
        except ValueError as exc:
            result.index_errors.append(str(exc))
            if catalog and sid:
                catalog.update_status(sid, indexing_status="failed")
    for owner, items in groups.items():
        try:
            index = build_index(owner, flat=owner.is_relative_to(root / "boards"), ocr=ocr, ocr_lang=ocr_lang)
            indexed = {d["path"]: d["sha256"] for d in index["documents"]}
            for path, sid in items:
                actual = indexed.get(path.relative_to(owner).as_posix())
                if not actual or actual != sha256_file(path):
                    raise ValueError(f"Incomplete index for {path.name}")
                if catalog and sid:
                    row = catalog.get(sid)
                    if not row or row["sha256"] != actual:
                        raise ValueError(f"Catalog digest mismatch for {path.name}")
                    catalog.update_status(sid, indexing_status="indexed")
            result.indexed.append(owner)
        except Exception as exc:
            result.index_errors.append(f"{owner}: {exc}")
            for _, sid in items:
                if catalog and sid:
                    catalog.update_status(sid, indexing_status="failed")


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
