"""Read-only PDF routing. A plan never reserves, creates or replaces a file."""

from __future__ import annotations

import re
import stat
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from vlp.util import is_windows_reserved, sha256_file

from .sources import FOLDERS

if TYPE_CHECKING:
    from vlp.lessons.exam_registry import Level

PAPER_KINDS = {
    "previous-papers",
    "answer-keys",
    "practice-papers",
    "practice-answers",
    "marking-schemes",
    "model-solutions",
    "model-drawings",
    "practical-guides",
}
SUBJECT_KINDS = set(FOLDERS) | PAPER_KINDS


@dataclass(frozen=True)
class Destination:
    relative_path: Path
    original_filename: str
    subjects: tuple[str, ...]
    status: str


def _component(part: str) -> str:
    if (
        not isinstance(part, str)
        or not part
        or part != part.strip()
        or part.endswith(".")
        or re.search(r'[<>:"/\\|?*\x00-\x1f\x7f]', part)
        or is_windows_reserved(part)
        or re.fullmatch(r"(?i)(?:CONIN\$|CONOUT\$|(?:COM|LPT)[\u00b9\u00b2\u00b3])", part.split(".")[0].rstrip())
        or len(part.encode("utf8")) > 255
    ):
        raise ValueError(f"Unsafe source component {part!r}")
    return part


def _pdf(name: str) -> str:
    _component(name)
    if not name.lower().endswith(".pdf") or not name[:-4] or name[:-4].endswith((" ", ".")):
        raise ValueError("Expected a PDF filename")
    return name


def _checked(root: Path, parts: tuple[str, ...]) -> Path:
    """Check every existing component including dangling links and Windows junctions."""
    path = root
    for i, part in enumerate(("", *parts)):
        if i:
            path = path / _component(part)
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f"Linked source component {path}")
        if not (stat.S_ISREG if i == len(parts) else stat.S_ISDIR)(info.st_mode):
            raise ValueError(f"Unexpected source component type {path}")
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Destination outside sources")
    return path


def validate_relative_path(root: Path, relative_path: Path | str) -> Path:
    """Resolve and validate a relative path under root without creating files or allowing links."""
    rel = Path(relative_path)
    if rel.is_absolute() or not rel.parts or any(part in ("", ".", "..") for part in rel.parts):
        raise ValueError(f"Unsafe relative source path {relative_path!r}")
    return _checked(root, rel.parts)


def legacy_subject_path(root: Path, mapping: dict[str, str], kind: str, filename: str) -> Path:
    """Keep the existing dashboard and ingest filename byte-for-byte."""
    if kind not in FOLDERS:
        raise ValueError("Invalid source kind")
    parts = tuple(mapping[key] for key in ("exam", "class", "paper", "subject"))
    return _checked(root, (*parts, kind, _pdf(filename)))


def _plan(root: Path, folders: tuple[str, ...], filename: str, subjects: tuple[str, ...], digest: str | None) -> Destination:
    name = unicodedata.normalize("NFC", _pdf(filename)[:-4]) + ".pdf"
    if digest is not None and not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("Expected a lowercase SHA-256 digest")
    path = _checked(root, (*folders, name))
    # Reuse exact legacy spellings, including an uppercase extension, on case-sensitive disks.
    if name != filename:
        legacy = _checked(root, (*folders, filename))
        if legacy.exists():
            if path.exists() and not legacy.samefile(path):
                raise ValueError("Ambiguous normalized filename")
            path = legacy
    status = "new"
    if path.exists():
        status = "duplicate" if digest and sha256_file(path) == digest else "conflict"
    return Destination(path.relative_to(root), filename, subjects, status)


def board_book(
    root: Path, board: str, level: str, medium: str, subject: str, filename: str, *, digest: str | None = None
) -> Destination:
    """All consumers reference the same board-owned relative path."""
    return _plan(root, ("boards", board, level, medium, subject), filename, (subject,), digest)


def resolve_destination(
    root: Path,
    level: Level,
    kind: str,
    filename: str,
    *,
    scope: str,
    stage: str | None = None,
    paper: str | None = None,
    subjects: tuple[str, ...] = (),
    year: int | None = None,
    medium: str | None = None,
    set_id: str | None = None,
    version: str | None = None,
    digest: str | None = None,
) -> Destination:
    """Route explicit metadata from a validated registry level. Never guess from PDF text."""
    if level.exam.casefold() in {"boards", "inbox", "subjects"}:
        raise ValueError("Reserved exam folder")
    if not isinstance(subjects, tuple) or len(set(subjects)) != len(subjects):
        raise ValueError("Expected distinct subject IDs")
    folders: tuple[str, ...] = (level.exam, level.level)
    if scope in ("exam", "level", "stage"):
        if kind not in {"syllabus", "practical-guides"} or paper is not None or subjects or set_id is not None:
            raise ValueError("Invalid scope for resource")
        if scope != "exam" and level.resources.get(kind) is False:
            raise ValueError("Inapplicable resource")
        if scope == "exam":
            folders = (level.exam,)
        if scope == "stage":
            if stage is None or stage not in level.stages:
                raise ValueError("Expected a configured stage")
            folders += ("stages", stage)
        elif stage is not None:
            raise ValueError("Unexpected stage")
    elif scope in ("paper", "subject"):
        if not paper:
            raise ValueError("Paper reference required")
        definition = level.resolve(paper, stage)
        resource = {"answer-keys": "answer_key", "previous-papers": "question_paper", "books": "book"}.get(kind, kind)
        if definition.resources.get(kind) is False or definition.resources.get(resource) is False:
            raise ValueError("Inapplicable resource")
        if any(s not in definition.subjects for s in subjects):
            raise ValueError("Unknown paper subject")
        if set_id is not None and definition.sets and set_id not in definition.sets:
            raise ValueError("Unknown paper set")
        folders += (definition.id,)
        if scope == "subject":
            if kind not in SUBJECT_KINDS or len(subjects) != 1:
                raise ValueError("Expected one subject and a subject resource")
            folders += subjects
        elif kind not in PAPER_KINDS:
            raise ValueError("Expected a paper resource")
    else:
        raise ValueError("Unknown scope")
    folders += (kind,)
    if year is not None:
        if type(year) is not int or not 1000 <= year <= 9999:
            raise ValueError("Invalid year")
        folders += (f"year-{year}",)
    if medium is not None:
        if level.medium and medium not in level.medium:
            raise ValueError("Unknown medium")
        folders += ("medium-" + _component(medium),)
    if set_id is not None:
        folders += ("set-" + _component(set_id),)
    if version is not None:
        folders += ("version-" + _component(version),)
    return _plan(root, folders, filename, subjects, digest)
