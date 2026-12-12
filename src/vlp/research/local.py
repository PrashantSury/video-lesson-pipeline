"""Search the user's own sources (syllabus, books, previous papers, answer keys, notes)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vlp.util import read_json

WORD = re.compile(r"[\w\u0900-\u097f]+", re.UNICODE)
FOLDER_WEIGHT = {"answer-keys": 3.0, "syllabus": 2.0, "previous-papers": 2.0, "books": 1.5,
                 "practice-papers": 1.2, "notes": 1.0}


@dataclass
class LocalHit:
    path: str
    folder: str
    page: int | None
    score: float
    snippet: str


def tokens(text: str) -> list[str]:
    return [t.lower() for t in WORD.findall(text) if len(t) > 1]


def search_index(index: dict[str, Any], query: str, limit: int = 8) -> list[LocalHit]:
    q = set(tokens(query))
    if not q:
        return []
    hits: list[LocalHit] = []
    for doc in index.get("documents", []):
        weight = FOLDER_WEIGHT.get(doc.get("folder", ""), 1.0)
        for page in doc.get("pages", []):
            text = page.get("text", "")
            words = tokens(text)
            if not words:
                continue
            matched = q & set(words)
            if not matched:
                continue
            score = weight * (len(matched) / len(q)) * (1 + min(5, sum(words.count(w) for w in matched)) / 10)
            hits.append(LocalHit(doc["path"], doc.get("folder", ""), page.get("page"), round(score, 3),
                                 _snippet(text, matched)))
    hits.sort(key=lambda h: -h.score)
    return hits[:limit]


def _snippet(text: str, matched: set[str], width: int = 220) -> str:
    low = text.lower()
    pos = min((low.find(w) for w in matched if low.find(w) >= 0), default=0)
    start = max(0, pos - width // 3)
    return " ".join(text[start:start + width].split())


def load_index(subject_dir: Path) -> dict[str, Any] | None:
    path = subject_dir / "index.json"
    return read_json(path) if path.is_file() else None


def indexed_excerpts(subject_dir: Path, hits: list[dict[str, Any]], query: str) -> dict[str, str]:
    """Expand recorded hits for script writers while keeping the research note's source IDs."""
    dirs = {"": subject_dir}
    dirs.update({"/".join(("boards", *d.parts[-4:])): d for d in book_dirs(subject_dir)})
    indexes = {label: load_index(directory) or {} for label, directory in dirs.items()}
    words = set(tokens(query))
    excerpts = {}
    for i, hit in enumerate(hits, 1):
        label, _, filename = hit["path"].rpartition("/")
        directory = label if label in dirs and label else ""
        path = filename if directory else hit["path"]
        for doc in indexes[directory].get("documents", []):
            if doc["path"] != path:
                continue
            for page in doc.get("pages", []):
                if page.get("page") == hit.get("page"):
                    excerpts[f"L{i}"] = _snippet(page["text"], words, width=2800)
                    break
    return excerpts


def book_dirs(subject_dir: Path) -> list[Path]:
    """Shared board-textbook folders (sources/boards/...) the exam of this subject folder links to with
    `book_sources:` in its exam.yaml. [] when there are none or the folder is not inside a sources/<exam>/ tree."""
    return book_dirs_checked(subject_dir)[0]


def book_dirs_checked(subject_dir: Path) -> tuple[list[Path], str | None]:
    """Like :func:`book_dirs`, plus a warning (None when fine) when exam.yaml / `book_sources:` is broken, so
    `research` and `plan` can say so instead of silently searching without the shared textbooks."""
    from vlp.boards import BoardError, book_dirs_for_subject_dir

    try:
        return book_dirs_for_subject_dir(subject_dir, strict=True), None
    except (BoardError, OSError) as exc:
        return [], f"warning: shared textbooks (exam.yaml book_sources:) were skipped: {exc}"


def search_books(dirs: list[Path], query: str, limit: int = 8) -> list[LocalHit]:
    """Search the index.json of each shared textbook folder (missing ones are skipped). Hit paths read
    `boards/<board>/<class>/<medium>/<subject>/<book.pdf>` so the report shows which shared book matched."""
    hits: list[LocalHit] = []
    for d in dirs:
        index = load_index(d)
        if not index:
            continue
        label = "/".join(("boards", *d.parts[-4:]))
        for hit in search_index(index, query, limit):
            hit.path = f"{label}/{hit.path}"
            hits.append(hit)
    hits.sort(key=lambda h: -h.score)
    return hits[:limit]


def search_all(subject_dir: Path, index: dict[str, Any] | None, query: str, limit: int = 8,
               shared: list[Path] | None = None) -> list[LocalHit]:
    """The subject's own index plus the shared textbooks linked by `book_sources:`, best hits first."""
    hits = search_index(index, query, limit) if index else []
    hits += search_books(book_dirs(subject_dir) if shared is None else shared, query, limit)
    hits.sort(key=lambda h: -h.score)
    return hits[:limit]
