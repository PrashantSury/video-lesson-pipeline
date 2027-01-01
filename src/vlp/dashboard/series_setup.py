"""Create a series from the Planner, list the lessons in its textbook, and show which files it uses.

Everything here reads the sources/ folder layout and the exam.yaml files by fixed rules. Nothing is downloaded and
no AI is used. A series file is created only when none exists, and never overwritten.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

from vlp.config import ConfigError, Project, Series
from vlp.dashboard.media import IDENT
from vlp.sources.boards import BoardError, boards_root, canonical_subject, read_exam_book_sources, slug
from vlp.sources.source_destinations import SUBJECT_KINDS
from vlp.sources.textbook import Contents, TextbookError, cached_contents, match_syllabus, syllabus_text

log = logging.getLogger(__name__)

SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
SKIP_TOP = {"boards", "inbox"}
LANGUAGES = {"mr": "Marathi", "en": "English", "hi": "Hindi"}
MEDIUM_LANGUAGE = {"marathi": "mr", "english": "en", "hindi": "hi"}
OCR_LANGS = {"mr": "mar", "hi": "hin", "en": "eng"}
EXAM_FILE_KINDS = {
    "syllabus": "Syllabus", "previous-papers": "Question paper", "answer-keys": "Answer key",
    "practice-papers": "Practice paper", "notes": "Notes", "books": "Textbook (in the exam folder)",
}
UPLOAD_KINDS = {"textbook": "Textbook", "syllabus": "Syllabus", "previous-papers": "Question paper",
                "answer-keys": "Answer key", "practice-papers": "Practice paper", "notes": "Notes"}


class SetupError(ValueError):
    """A plain-language refusal, safe to show as is."""


def nice(name: str) -> str:
    """'class-4' -> 'Class 4', 'paper-1' -> 'Paper 1', 'single' -> 'Single paper', 'marathi' -> 'Marathi'."""
    if name == "single":
        return "Single paper"
    return " ".join(part.capitalize() for part in name.split("-"))


def _yaml(path: Path) -> dict[str, Any]:
    from vlp.yaml_cache import load_yaml_cached

    try:
        data = load_yaml_cached(path) or {}
    except (OSError, yaml.YAMLError):
        return {}
    return data if isinstance(data, dict) else {}


def _dirs(folder: Path) -> list[Path]:
    if not folder.is_dir() or folder.is_symlink():
        return []
    return sorted(p for p in folder.iterdir() if p.is_dir() and not p.is_symlink() and SLUG.fullmatch(p.name))


def _safe_class(value: str) -> str:
    from vlp.sources.boards import normalize_class

    try:
        return normalize_class(value)
    except ValueError:
        return slug(value)


def expected_books(
    sources_root: Path,
    exam: str,
    klass: str,
    subject: str,
    *,
    _exam_books: tuple[list[dict[str, Any]], str] | None = None,
) -> list[dict[str, Any]]:
    """The shared textbook folders exam.yaml links to for this class and subject, found on disk or not."""
    try:
        entries, exam_medium = (
            _exam_books if _exam_books is not None else read_exam_book_sources(sources_root, exam)
        )
    except (BoardError, OSError):
        return []
    want_class = _safe_class(klass)
    want_subject = canonical_subject(subject)
    out: dict[str, dict[str, Any]] = {}
    root = boards_root(sources_root)
    for e in entries:
        classes = [_safe_class(c) for c in e["class"]]
        if classes and not any(c in ("*", "all", "any") for c in e["class"]) and want_class not in classes:
            continue
        subjects = [canonical_subject(s) for s in e["subject"]]
        mapped = e["subject_map"].get(want_subject)
        if mapped is None and subjects and not any(s in ("*", "all", "any") for s in e["subject"]) \
                and want_subject not in subjects:
            continue
        folders = mapped or [want_subject]
        mediums = [slug(m) for m in e["medium"] if m.strip() not in ("*", "all", "any")] or (
            [exam_medium] if exam_medium else [])
        book_classes = [_safe_class(c) for c in e["book_class"]] or [want_class]
        for bclass in book_classes:
            for medium in mediums:
                for folder in folders:
                    parts = [e["board"], bclass, medium, folder]
                    if not all(SLUG.fullmatch(p) for p in parts):
                        continue
                    path = root.joinpath(*parts)
                    pdfs = sorted(p.name for p in path.glob("*.pdf")) if path.is_dir() and not path.is_symlink() else []
                    rel = "/".join(["boards", *parts])
                    label = f"{nice(e['board'])} {nice(bclass)} {nice(folder)}"
                    if medium != folder:
                        label += f" ({nice(medium)} medium)"
                    out[rel] = {"label": label, "folder": rel, "found": bool(pdfs), "files": pdfs,
                                "board": e["board"], "class": bclass, "medium": medium, "subject": folder}
    return list(out.values())


def catalog(project: Project) -> dict[str, Any]:
    """Exams, classes, papers and subjects from sources/, with the linked textbooks for each subject."""
    root = project.root / "sources"
    exams = []
    for exam_dir in _dirs(root):
        if exam_dir.name in SKIP_TOP or not (exam_dir / "exam.yaml").is_file():
            continue
        data = _yaml(exam_dir / "exam.yaml")
        medium = slug(str(data.get("medium") or "")) if data.get("medium") else ""
        try:
            exam_books: tuple[list[dict[str, Any]], str] | None = read_exam_book_sources(root, exam_dir.name)
        except (BoardError, OSError):
            exam_books = ([], "")
        classes = []
        for class_dir in _dirs(exam_dir):
            papers = []
            for paper_dir in _dirs(class_dir):
                paper_meta = _yaml(paper_dir / "paper.yaml")
                declared = paper_meta.get("subjects")
                allowed = set(declared.keys()) if isinstance(declared, dict) and declared else None
                subjects = [
                    {"key": s.name, "label": nice(s.name),
                     "books": expected_books(root, exam_dir.name, class_dir.name, s.name, _exam_books=exam_books)}
                    for s in _dirs(paper_dir)
                    if s.name not in SUBJECT_KINDS and (allowed is None or s.name in allowed)
                ]
                if subjects:
                    papers.append({"key": paper_dir.name, "label": nice(paper_dir.name), "subjects": subjects})
            if papers:
                classes.append({"key": class_dir.name, "label": nice(class_dir.name), "papers": papers})
        if classes:
            name = " ".join(str(data.get("name") or nice(exam_dir.name)).split())[:120]
            exams.append({"key": exam_dir.name, "label": name, "language": MEDIUM_LANGUAGE.get(medium, "en"),
                          "classes": classes})
    return {"exams": exams, "languages": [{"key": k, "label": v} for k, v in LANGUAGES.items()]}


def series_keys(project: Project) -> list[str]:
    folder = project.root / "content" / "series"
    return sorted(p.stem for p in folder.glob("*.yaml")
                  if IDENT.fullmatch(p.stem) and not p.is_symlink() and p.resolve().parent == folder.resolve())


def create_series(
    project: Project,
    exam: str,
    klass: str,
    paper: str,
    subject: str,
    language: str,
    *,
    _catalog: dict[str, Any] | None = None,
) -> tuple[str, bool, str]:
    """(series key, created, plain message). An existing series for the same subject is reused, never replaced."""
    if language not in LANGUAGES:
        raise SetupError("Choose a language.")
    cat = _catalog if _catalog is not None else catalog(project)
    exam_entry = next((e for e in cat["exams"] if e["key"] == exam), None)
    class_entry = next((c for c in (exam_entry or {}).get("classes", []) if c["key"] == klass), None)
    paper_entry = next((p for p in (class_entry or {}).get("papers", []) if p["key"] == paper), None)
    subject_entry = next((s for s in (paper_entry or {}).get("subjects", []) if s["key"] == subject), None)
    if not (exam_entry and class_entry and paper_entry and subject_entry):
        raise SetupError("Choose the exam, class, paper and subject from the lists.")
    wanted = {"exam": exam, "class": klass, "paper": paper, "subject": subject}
    for key in series_keys(project):
        try:
            data = project.series(key).data
        except (ConfigError, OSError, ValueError):
            continue
        if isinstance(data.get("sources"), dict) and all(str(data["sources"].get(k)) == v for k, v in wanted.items()):
            return key, False, f"You already have a series for this subject: {key}. It is now selected."
    key = f"{exam}-{klass}-{subject}" if paper == "single" else f"{exam}-{klass}-{paper}-{subject}"
    key = re.sub(r"-+", "-", key)[:100]
    if not IDENT.fullmatch(key):
        raise SetupError("This choice cannot be used as a series name.")
    folder = project.root / "content" / "series"
    if folder.is_symlink():
        raise SetupError("The series folder is not safe to write to.")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{key}.yaml"
    data = {
        "name": key,
        "language": language,
        "audience": f"{class_entry['label']} students preparing for {exam_entry['label']} ({subject_entry['label']})",
        "style": {"qa": {"duration_min": 180, "duration_max": 420}},
        "sources": wanted,
        "episodes": [],
    }
    text = ("# Created from the Planner (New series). Lessons are added from the Planner.\n"
            + yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
    try:
        with path.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    except FileExistsError:
        return key, False, f"The series {key} already exists. It is now selected."
    syllabus_dir = project.root / "sources" / exam / klass / paper / subject / "syllabus"
    has_local_syllabus = syllabus_dir.is_dir() and any(
        p.is_file() and not p.name.startswith(".") for p in syllabus_dir.iterdir()
    )
    if has_local_syllabus:
        try:
            init = initialize_series_for_preparation(project, key)
        except (SetupError, OSError, ValueError, yaml.YAMLError) as exc:
            log.warning("Series initialization failed for %s: %s", key, exc)
            return key, True, f"Series {key} created, but initialization failed: {exc}"
        ep_count = int(init.get("syllabus_episodes_count") or 0)
        if ep_count > 0:
            return key, True, f"Series {key} created with {ep_count} syllabus lesson(s)."
        return (
            key,
            True,
            f"Series {key} created. No structured syllabus lessons could be auto-extracted from the local syllabus "
            "file (for example, a scanned PDF) — upload a CSV/XLSX/JSON/text syllabus or add lessons manually.",
        )
    return key, True, f"Series {key} created."


# ---------------------------------------------------------------- the series' textbooks
def series_mapping(series: Series) -> dict[str, str]:
    src = series.data.get("sources")
    if not isinstance(src, dict) or any(not isinstance(src.get(k), str) or not SLUG.fullmatch(src[k])
                                        for k in ("exam", "class", "paper", "subject")):
        raise SetupError("This series has no exam, class, paper and subject yet, so its textbook is unknown.")
    return {k: str(src[k]) for k in ("exam", "class", "paper", "subject")}


def series_books(series: Series) -> list[dict[str, Any]]:
    m = series_mapping(series)
    return expected_books(series.sources_root, m["exam"], m["class"], m["subject"])


def textbook_pdfs(series: Series) -> list[tuple[dict[str, Any], Path]]:
    root = series.sources_root.resolve()
    out = []
    for book in series_books(series):
        folder = series.sources_root / book["folder"]
        for name in book["files"]:
            path = folder / name
            if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root):
                out.append((book, path))
    return out


def contents_cache(series: Series) -> Path:
    if not IDENT.fullmatch(series.name) or not series.out_dir.resolve().is_relative_to(
            series.project.output_dir.resolve()):
        raise SetupError("This series has an unusual name, so its textbook can't be read here.")
    return series.out_dir / "textbook-contents.json"


def chapter_ref(contents: Contents, number: int) -> str:
    return f"{contents.sha256[:12]}-{number}"


def textbook_chapters(series: Series, *, allow_ocr: bool = True) -> dict[str, Any]:
    """Chapters of the series' textbook(s) as tickable lessons, with syllabus marks when a syllabus exists."""
    try:
        books = series_books(series)
    except SetupError as exc:
        return {"books": [], "chapters": [], "problem": str(exc), "syllabus": None}
    lang = OCR_LANGS.get(series.language, "eng")
    existing = {_norm_topic(str(ep.get("topic", ""))) for ep in series.data.get("episodes", [])}
    linked = {str((ep.get("textbook") or {}).get("ref")) for ep in series.data.get("episodes", [])
              if isinstance(ep.get("textbook"), dict)}
    chapters: list[dict[str, Any]] = []
    problems: list[str] = []
    all_parsed = []
    for book, path in textbook_pdfs(series):
        try:
            contents = cached_contents(path, contents_cache(series), lang=lang, allow_ocr=allow_ocr)
        except (TextbookError, SetupError, OSError) as exc:
            problems.append(f"{book['label']}: {exc}")
            continue
        if contents.problem and not contents.chapters:
            problems.append(f"{book['label']} ({path.name}): {contents.problem}")
            continue
        if contents.problem:
            problems.append(contents.problem)
        all_parsed.extend(contents.chapters)
        for c in contents.chapters:
            ref = chapter_ref(contents, c.number)
            chapters.append({
                "ref": ref, "number": c.number, "title": c.title, "pages": c.pages if c.pdf_start else None,
                "book": book["label"], "file": f"{book['folder']}/{path.name}",
                "already": ref in linked or _norm_topic(c.title) in existing
                or _norm_topic(_core(c.title)) in existing,
            })
    syllabus = _syllabus(series, all_parsed, lang, allow_ocr)
    problem: str | None
    if syllabus and syllabus["on"]:
        for item in chapters:
            item["on_syllabus"] = syllabus["on"].get(item["number"])
    if not books:
        problem = "This exam has no textbook linked for this subject, so lessons can't be listed from a book."
    elif not any(b["found"] for b in books):
        problem = ("The textbook for this series isn't on this PC yet: " + ", ".join(b["label"] for b in books)
                   + ". Add it with Add PDF → Textbook.")
    elif not chapters:
        problem = " ".join(problems) or "The textbook's contents page could not be read."
    else:
        problem = " ".join(dict.fromkeys(problems)) or None
    return {"books": books, "chapters": chapters, "problem": problem,
            "syllabus": {"files": syllabus["files"], "missing": syllabus["missing"]} if syllabus else None}


def _syllabus(series: Series, chapters: list[Any], lang: str, allow_ocr: bool) -> dict[str, Any] | None:
    folder = series.subject_dir / "syllabus"
    if not folder.is_dir() or folder.is_symlink():
        return None
    files = sorted(p for p in folder.iterdir()
                   if p.suffix.lower() in (".pdf", ".txt") and p.is_file() and not p.is_symlink())
    if not files:
        return None
    text = ""
    for path in files[:3]:
        try:
            text += "\n" + syllabus_text(path, lang=lang, allow_ocr=allow_ocr)
        except (TextbookError, OSError):
            continue
    if not text.strip():
        return {"files": [p.name for p in files], "on": {}, "missing": []}
    on, missing = match_syllabus(chapters, text)
    return {"files": [p.name for p in files], "on": on, "missing": missing}


def _core(title: str) -> str:
    return re.sub(r"\s*\([^)]*\)\s*$", "", title)


def _norm_topic(text: str) -> str:
    return " ".join(text.split()).casefold()


def chapter_records(series: Series, refs: list[str]) -> list[dict[str, Any]]:
    """Episode fields for the chosen chapters, read again from the textbook (never from the browser)."""
    if not isinstance(refs, list) or not 1 <= len(refs) <= 60 or any(
            not isinstance(r, str) or not re.fullmatch(r"[0-9a-f]{12}-\d{1,3}", r) for r in refs):
        raise SetupError("Tick at least one lesson from the list.")
    lang = OCR_LANGS.get(series.language, "eng")
    found: dict[str, dict[str, Any]] = {}
    for book, path in textbook_pdfs(series):
        try:
            contents = cached_contents(path, contents_cache(series), lang=lang)
        except (TextbookError, OSError) as exc:
            raise SetupError(str(exc) if isinstance(exc, TextbookError) else "The textbook could not be read.") from exc
        for c in contents.chapters:
            ref = chapter_ref(contents, c.number)
            if ref in refs:
                info: dict[str, Any] = {"ref": ref, "file": f"{book['folder']}/{path.name}", "chapter": c.number}
                if c.pdf_start and c.pdf_end:
                    info.update({"pages": [c.page, c.end or c.page], "pdf_pages": [c.pdf_start, c.pdf_end]})
                found[ref] = {"topic": c.title[:200], "textbook": info}
    missing = [r for r in refs if r not in found]
    if missing:
        raise SetupError("The textbook changed since the list was shown. Press Find lessons in the textbook again.")
    return [found[r] for r in refs]


def _exam_official_links(sources_root: Path, exam: str) -> list[str]:
    """Collect official exam website links recorded in sources/<exam>/exam.yaml."""
    if not exam or not SLUG.fullmatch(exam):
        return []
    exam_yaml = sources_root / exam / "exam.yaml"
    if not exam_yaml.is_file() or exam_yaml.is_symlink():
        return []
    data = _yaml(exam_yaml)
    links: list[str] = []
    seen: set[str] = set()

    def _add(url: Any) -> None:
        if not isinstance(url, str):
            return
        cleaned = url.strip()
        if not (cleaned.startswith("https://") or cleaned.startswith("http://")):
            return
        if cleaned not in seen:
            seen.add(cleaned)
            links.append(cleaned)

    for src in data.get("official_sources") or []:
        if not isinstance(src, dict):
            continue
        doc_types = src.get("document_types") or []
        for entry in src.get("entry_urls") or []:
            if not isinstance(entry, dict):
                continue
            kinds = entry.get("kinds") or doc_types
            if not kinds or "syllabus" in kinds:
                _add(entry.get("url"))
    for link in data.get("links") or []:
        _add(link)
    return links


def series_syllabus_lessons(series: Series) -> dict[str, Any]:
    """Official syllabus objectives for a series, matching Syllabus coverage and citing official sites."""
    from vlp.sources.syllabus import curriculum, subtopic_episode_id

    try:
        mapping = series_mapping(series)
    except SetupError as exc:
        return {
            "objectives": [],
            "subject_weight": None,
            "official_links": [],
            "syllabus_files": [],
            "problem": str(exc),
        }

    official_links = _exam_official_links(series.sources_root, mapping["exam"])
    syl_dir = series.subject_dir / "syllabus"
    syllabus_files: list[str] = []
    if syl_dir.is_dir() and not syl_dir.is_symlink():
        syllabus_files = sorted(
            p.name for p in syl_dir.iterdir()
            if p.is_file() and not p.is_symlink()
            and p.suffix.lower() in (".pdf", ".json", ".txt", ".md")
            and p.name.lower() != "readme.md"
        )

    rows = curriculum(series)
    episodes_data = [e for e in (series.data.get("episodes") or []) if isinstance(e, dict)]
    existing_obj_ids = {str(e.get("syllabus_objective_id") or e.get("objective_id") or "") for e in episodes_data}
    existing_ep_ids = {str(e.get("id") or "") for e in episodes_data}

    objectives: list[dict[str, Any]] = []
    for r in rows:
        obj_id = str(r.get("id") or "")
        ep_id = str(r.get("episode_id") or subtopic_episode_id(obj_id))
        linked_eps = sorted(str(k) for k in (r.get("lessons") or {}))
        already = bool(linked_eps) or obj_id in existing_obj_ids or ep_id in existing_ep_ids
        objectives.append({
            "id": obj_id,
            "episode_id": ep_id,
            "topic": str(r.get("topic") or ""),
            "objective": str(r.get("objective") or ""),
            "unit_weight": r.get("unit_weight"),
            "weight": r.get("weight"),
            "source": str(r.get("source") or ""),
            "line": r.get("line"),
            "verification_status": str(r.get("verification_status") or ""),
            "already": already,
            "episodes": linked_eps,
        })

    subject_weight = rows[0].get("subject_weight") if rows else None
    problem: str | None = None
    if not objectives:
        if syllabus_files:
            problem = (
                "No structured syllabus objectives could be extracted from "
                + ", ".join(syllabus_files)
                + ". Upload a CSV/XLSX/JSON/text syllabus or check the official exam site links below."
            )
        else:
            problem = (
                "No syllabus file is on this PC for this series yet. "
                "Add one with Add PDF → Syllabus or check the official exam site links below."
            )
    return {
        "scope": {**mapping, "language": series.language},
        "objectives": objectives,
        "subject_weight": subject_weight,
        "official_links": official_links,
        "syllabus_files": syllabus_files,
        "problem": problem,
    }


def series_files(series: Series) -> dict[str, Any]:
    """'Files this series uses': linked shared textbooks plus the files in the series' exam folder."""
    try:
        books = series_books(series)
    except SetupError as exc:
        return {"textbooks": [], "exam_files": [], "problem": str(exc)}
    exam_files = []
    root = series.sources_root.resolve()
    subject = series.subject_dir
    if subject.is_dir() and not subject.is_symlink() and subject.resolve().is_relative_to(root):
        for kind, label in EXAM_FILE_KINDS.items():
            folder = subject / kind
            if folder.is_dir() and not folder.is_symlink():
                for path in sorted(folder.iterdir()):
                    if path.is_file() and not path.is_symlink() and path.suffix.lower() in (".pdf", ".json", ".txt") \
                            and path.name != "README.md":
                        exam_files.append({"kind": label, "name": path.name})
    return {"textbooks": books, "exam_files": exam_files, "problem": None}


def _infer_language(subject: str, exam_medium: str | None = None) -> str:
    low = subject.strip().lower()
    if low in ("marathi", "mr"):
        return "mr"
    if low in ("hindi", "hi"):
        return "hi"
    if low in ("english", "en"):
        return "en"
    if exam_medium:
        return MEDIUM_LANGUAGE.get(exam_medium.strip().lower(), "en")
    return "en"


def ensure_series_from_sources(
    project: Project,
    exam: str,
    klass: str,
    paper: str,
    subject: str,
    language: str | None = None,
    *,
    populate_syllabus: bool = True,
    _catalog: dict[str, Any] | None = None,
) -> tuple[str, bool, str]:
    """Find or automatically create a series from sources/, populated with official syllabus sub-topics.

    Reuses create_series() and syllabus.syllabus_episodes_for_scope() without requiring
    templates/<series>.syllabus.json. Never overwrites an existing series.
    """
    from vlp.sources.syllabus import syllabus_episodes_for_scope

    resolved_lang = language or _infer_language(subject)
    key, created, msg = create_series(project, exam, klass, paper, subject, resolved_lang, _catalog=_catalog)
    if created and populate_syllabus:
        init_error: str | None = None
        try:
            initialize_series_for_preparation(project, key)
        except (SetupError, OSError, ValueError, yaml.YAMLError) as exc:
            init_error = str(exc)
            log.warning("Series initialization failed for %s: %s", key, exc)
        series_path = project.root / "content" / "series" / f"{key}.yaml"
        raw = yaml.safe_load(series_path.read_text(encoding="utf-8")) or {}
        if isinstance(raw, dict) and not raw.get("episodes"):
            episodes = syllabus_episodes_for_scope(
                exam, klass, paper, subject, sources_root=project.root / "sources"
            )
            if episodes:
                raw["episodes"] = episodes
                series_path.write_text(
                    "# Auto-created from sources/ with official syllabus sub-topics.\n"
                    + yaml.safe_dump(raw, sort_keys=False, allow_unicode=True),
                    encoding="utf-8",
                )
        if init_error:
            return key, created, f"{msg} Initialization warning: {init_error}"
    return key, created, msg


def textbook_destination(series: Series) -> Path | None:
    """Where an uploaded textbook goes: the first linked shared-textbook folder, or None if the exam links none."""
    books = series_books(series)
    if not books:
        return None
    book = books[0]
    return boards_root(series.sources_root) / book["board"] / book["class"] / book["medium"] / book["subject"]


def _scope_language(
    project: Project,
    exam: str,
    subject: str,
    *,
    exams: list[dict[str, Any]] | None = None,
) -> str:
    if exams is None:
        try:
            exams = catalog(project)["exams"]
        except (OSError, ValueError):
            exams = []
    entry = next((e for e in exams if e["key"] == exam), None)
    if entry and entry.get("language") in LANGUAGES:
        return str(entry["language"])
    return _infer_language(subject)


def sync_series_syllabus_episodes(
    project: Project,
    key: str,
    *,
    prune_non_syllabus: bool = True,
) -> list[str]:
    """Make one series list one episode per official syllabus sub-topic in syllabus order.

    Preserves existing syllabus episode entries (and any approved/uploaded episodes), removes
    unapproved non-syllabus lessons when ``prune_non_syllabus=True``, and keeps
    ``planner-order.json`` aligned with the official syllabus order. Returns plain notes.
    """
    import json

    from vlp.manifest import StateStore
    from vlp.sources.syllabus import syllabus_episodes_for_scope
    from vlp.sources.textbook import deduplicate_episode_entries, repair_text
    from vlp.util import atomic_write_json

    path = project.root / "content" / "series" / f"{key}.yaml"
    if path.is_symlink() or not path.is_file():
        return []
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        return []
    src = raw.get("sources")
    if not isinstance(src, dict) or any(not isinstance(src.get(k), str) for k in ("exam", "class", "paper", "subject")):
        return []
    wanted = syllabus_episodes_for_scope(
        src["exam"], src["class"], src["paper"], src["subject"], sources_root=project.root / "sources"
    )
    if not wanted:
        return []

    notes: list[str] = []
    episodes = [dict(e) for e in (raw.get("episodes") or []) if isinstance(e, dict)]
    syllabus_eps = [e for e in episodes if e.get("syllabus_objective_id")]
    other_eps = [e for e in episodes if not e.get("syllabus_objective_id")]

    by_obj = {str(e.get("syllabus_objective_id")): e for e in syllabus_eps if e.get("syllabus_objective_id")}
    by_id = {str(e.get("id")): e for e in syllabus_eps if e.get("id")}

    ordered_syllabus: list[dict[str, Any]] = []
    added_count = 0
    for w in wanted:
        obj_id = str(w["syllabus_objective_id"])
        ep_id = str(w["id"])
        existing = by_obj.get(obj_id) or by_id.get(ep_id)
        if existing is not None:
            bare_topic = f"{obj_id} {w['subtopic']}"
            if existing.get("topic") == bare_topic and w["topic"] != bare_topic:
                existing["topic"] = w["topic"]
            ordered_syllabus.append(existing)
        else:
            ordered_syllabus.append(w)
            added_count += 1
    if added_count:
        notes.append(f"Added {added_count} syllabus sub-topic lesson(s).")

    kept_other: list[dict[str, Any]] = []
    if other_eps:
        if prune_non_syllabus:
            state_path = project.output_dir / key / "state.json"
            state_eps: dict[str, Any] = {}
            if state_path.is_file() and not state_path.is_symlink():
                try:
                    state_data = json.loads(state_path.read_text(encoding="utf-8"))
                    if isinstance(state_data, dict) and isinstance(state_data.get("episodes"), dict):
                        state_eps = state_data["episodes"]
                except (OSError, ValueError):
                    state_eps = {}
            store = StateStore(state_path) if state_path.is_file() and not state_path.is_symlink() else None
            removed_ids: list[str] = []
            for ep in other_eps:
                ep_id = str(ep.get("id") or "")
                protected = False
                if store is not None and ep_id in state_eps:
                    try:
                        st = store.episode(ep_id)
                        if st.at_least("approved") or st.data.get("upload") or st.imported:
                            protected = True
                    except (OSError, ValueError, KeyError):
                        pass
                if protected:
                    kept_other.append(ep)
                else:
                    removed_ids.append(ep_id)
            if removed_ids:
                notes.append(f"Removed {len(removed_ids)} non-syllabus lesson(s): {', '.join(removed_ids)}.")
        else:
            kept_other, dropped = deduplicate_episode_entries(other_eps)
            for item in dropped:
                notes.append(f"Removed duplicate {item['dropped_id']} (same as {item['kept_id']}).")
            for ep in kept_other:
                if isinstance(ep.get("topic"), str):
                    fixed = repair_text(ep["topic"])
                    if fixed != ep["topic"]:
                        notes.append(f"Fixed OCR text in {ep.get('id')}: {ep['topic']} -> {fixed}.")
                        ep["topic"] = fixed

    new_episodes = [*ordered_syllabus, *kept_other]
    if new_episodes != list(raw.get("episodes") or []):
        if not added_count and not any(n.startswith("Removed") for n in notes):
            notes.append("Reordered lessons to match official syllabus order.")
        raw["episodes"] = new_episodes
        path.write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8", newline="\n")

    # Sync planner-order.json if present so Production order matches the official syllabus order.
    order_path = project.output_dir / key / "planner-order.json"
    if order_path.is_file() and not order_path.is_symlink():
        desired_order = [str(e.get("id")) for e in new_episodes if e.get("id")]
        try:
            current_order = json.loads(order_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            current_order = None
        if current_order != desired_order:
            atomic_write_json(order_path, desired_order)
            notes.append("Synced production order with official syllabus order.")
    return notes


def discover_series_from_sources(project: Project) -> list[dict[str, Any]]:
    """Create or find a series for every sources/ scope that has an official syllabus.

    No manual "New series" step is needed for configured scopes. Reuses ensure_series_from_sources.
    """
    results: list[dict[str, Any]] = []
    try:
        cat = catalog(project)
        exams = cat["exams"]
    except (OSError, ValueError):
        return results
    for exam in exams:
        for klass in exam["classes"]:
            for paper in klass["papers"]:
                for subject in paper["subjects"]:
                    scope = (exam["key"], klass["key"], paper["key"], subject["key"])
                    if not syllabus_scope_available(project, *scope):
                        continue
                    try:
                        key, created, _ = ensure_series_from_sources(
                            project,
                            *scope,
                            language=_scope_language(project, exam["key"], subject["key"], exams=exams),
                            _catalog=cat,
                        )
                        init = initialize_series_for_preparation(project, key)
                        notes = list(init["notes"])
                    except (SetupError, OSError, ValueError, yaml.YAMLError) as exc:
                        log.warning("Series discovery/initialization failed for %s: %s", scope, exc)
                        results.append({
                            "series": "",
                            "scope": {
                                "exam": scope[0],
                                "class": scope[1],
                                "paper": scope[2],
                                "subject": scope[3],
                            },
                            "created": False,
                            "initialized": False,
                            "error": str(exc),
                            "notes": [f"Initialization failed: {exc}"],
                        })
                        continue
                    results.append({
                        "series": key,
                        "created": created,
                        "initialized": True,
                        "notes": notes,
                        "initialization": init,
                    })
    return results


def initialize_series_for_preparation(project: Project, key: str) -> dict[str, Any]:
    """Automatically initialize a newly created or discovered series for source-driven preparation.

    Resolves exam/class/paper/subject/medium, reconciles official syllabus episodes, discovers
    local sources, selects the applicable source_mode and subject strategy, and enables single/bulk
    preparation and teacher review — without triggering video rendering or bypassing review.
    """
    from vlp.lessons.lesson_prep import resolve_series_source_mode
    from vlp.sources.source_intelligence import canonical_subject_name, discover_subject_source_files
    from vlp.sources.syllabus import curriculum
    from vlp.subject_strategies import ScaffoldStrategy, resolve_strategy

    notes = sync_series_syllabus_episodes(project, key)
    series = project.series(key)
    raw_src = series.data.get("sources")
    src: dict[str, Any] = raw_src if isinstance(raw_src, dict) else {}
    exam = str(src.get("exam") or "")
    klass = str(src.get("class") or "")
    paper = str(src.get("paper") or "")
    subject = str(src.get("subject") or "")
    canonical_subj = canonical_subject_name(subject, language=series.language)

    rows = curriculum(series)
    files_by_kind = discover_subject_source_files(series)
    files_map = {k: [p.as_posix() for p in v] for k, v in files_by_kind.items()}
    mode_info = resolve_series_source_mode(
        series,
        files_map,
        canonical_subject=canonical_subj,
        syllabus_present=bool(rows),
    )
    strategy = resolve_strategy({
        "subject": canonical_subj or subject,
        "topic_title": str(rows[0].get("objective") or "") if rows else "",
        "source_mode": mode_info["strategy_source_mode"],
        "language": series.language,
    })
    strategy_supported = not isinstance(strategy, ScaffoldStrategy) or canonical_subj == "marathi"
    syllabus_eps = [
        ep for ep in (series.data.get("episodes") or [])
        if isinstance(ep, dict) and (ep.get("syllabus_objective_id") or ep.get("syllabus_subtopic_id"))
    ]
    return {
        "series": key,
        "exam": exam,
        "class_level": klass,
        "paper": paper,
        "subject": subject,
        "canonical_subject": canonical_subj,
        "language": series.language,
        "syllabus_objectives_count": len(rows),
        "syllabus_episodes_count": len(syllabus_eps),
        "discovered_sources": {k: len(v) for k, v in files_by_kind.items()},
        "source_mode": mode_info["source_mode"],
        "strategy_source_mode": mode_info["strategy_source_mode"],
        "source_mode_reason": mode_info["reason"],
        "strategy": strategy.strategy_id,
        "strategy_supported": strategy_supported,
        "preparation_enabled": True,
        "teacher_review_enabled": True,
        "bulk_preparation_enabled": True,
        "video_production_enabled": True,
        "auto_render_triggered": False,
        "notes": notes,
    }


def syllabus_scope_available(project: Project, exam: str, klass: str, paper: str, subject: str) -> bool:
    from vlp.sources.syllabus import official_syllabus_rows

    try:
        return bool(official_syllabus_rows(exam, klass, paper, subject, sources_root=project.root / "sources"))
    except (OSError, ValueError):
        return False
