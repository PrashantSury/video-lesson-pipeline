"""Persistent dashboard source records and bounded PDF intake."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import uuid
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from vlp.config import ConfigError, Project
from vlp.dashboard.media import IDENT
from vlp.sources import FOLDERS
from vlp.util import sha256_file

UPLOAD_MAX_BYTES = 50 * 1024 * 1024
UPLOAD_MAX_BYTES_CAP = 250 * 1024 * 1024
MAX_PDF_PAGES = 2000
FILENAME_MAX_LENGTH = 120
_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{n}" for n in range(1, 10)),
    *(f"LPT{n}" for n in range(1, 10)),
}
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_ID = re.compile(r"^[a-f0-9]{32}$")


class SourceError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def upload_limit() -> int:
    raw = os.environ.get("VLP_DASHBOARD_MAX_PDF_BYTES")
    if raw is None:
        return UPLOAD_MAX_BYTES
    try:
        value = int(raw)
    except ValueError as exc:
        raise SourceError("INVALID_UPLOAD_LIMIT", "Dashboard PDF upload limit configuration is invalid.") from exc
    if not 1024 <= value <= UPLOAD_MAX_BYTES_CAP:
        raise SourceError("INVALID_UPLOAD_LIMIT", "Dashboard PDF upload limit must be between 1 KiB and 250 MiB.")
    return value


def safe_filename(value: str) -> str:
    if (
        not value
        or len(value) > FILENAME_MAX_LENGTH
        or value != value.strip()
        or value in {".", ".."}
        or "/" in value
        or "\\" in value
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
        or Path(value).name != value
        or not value.lower().endswith(".pdf")
    ):
        raise SourceError("INVALID_FILENAME", "Use a simple PDF filename without path characters.")
    stem = value.rsplit(".", 1)[0]
    if stem.rstrip(" .").upper() in _RESERVED or stem.endswith((" ", ".")):
        raise SourceError("INVALID_FILENAME", "This filename is reserved on Windows.")
    return value


def source_mapping(project: Project, series_key: str) -> tuple[Any, dict[str, str]]:
    if not IDENT.fullmatch(series_key):
        raise SourceError("INVALID_SERIES", "Select an existing series.")
    try:
        series = project.series(series_key)
    except (ConfigError, OSError, ValueError) as exc:
        raise SourceError("INVALID_SERIES", "Select an existing series.") from exc
    sources = series.data.get("sources")
    required = ("exam", "class", "paper", "subject")
    if not isinstance(sources, dict) or any(
        not isinstance(sources.get(field), str) or not _SLUG.fullmatch(sources[field])
        for field in required
    ):
        raise SourceError("SOURCE_MAPPING_REQUIRED", "This series needs exam, class, paper and subject source settings.")
    return series, {field: str(sources[field]) for field in required}


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


class SourceStore:
    def __init__(self, path: Path, *, create: bool = True):
        self.path = path
        if not create and not path.is_file():
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        if create:
            with closing(sqlite3.connect(path, timeout=2)) as db:
                db.execute("""
                    CREATE TABLE IF NOT EXISTS source_files (
                        id TEXT PRIMARY KEY,
                        series TEXT NOT NULL,
                        source_ref TEXT NOT NULL DEFAULT '',
                        kind TEXT NOT NULL,
                        filename TEXT NOT NULL,
                        relative_path TEXT NOT NULL,
                        sha256 TEXT NOT NULL,
                        size INTEGER NOT NULL,
                        pages INTEGER NOT NULL,
                        status TEXT NOT NULL,
                        error_code TEXT,
                        indexed INTEGER NOT NULL DEFAULT 0,
                        created_utc TEXT NOT NULL,
                        updated_utc TEXT NOT NULL,
                        UNIQUE(series, kind, filename, sha256)
                    )
                """)
                db.execute("CREATE INDEX IF NOT EXISTS source_files_lookup ON source_files(series, kind, status)")
                columns = {column[1] for column in db.execute("PRAGMA table_info(source_files)")}
                if "source_ref" not in columns:
                    db.execute("ALTER TABLE source_files ADD COLUMN source_ref TEXT NOT NULL DEFAULT ''")
                db.commit()

    def add(self, row: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            columns = [column[1] for column in db.execute("PRAGMA table_info(source_files)")]
            same_name = db.execute(
                """SELECT * FROM source_files WHERE series=? AND kind=? AND filename=?
                   ORDER BY created_utc DESC LIMIT 1""",
                (row["series"], row["kind"], row["filename"]),
            ).fetchone()
            if same_name:
                previous = dict(zip(columns, same_name, strict=True))
                if previous["sha256"] == row["sha256"]:
                    return "duplicate", previous
                raise SourceError("NAME_CONFLICT", "A different PDF with this name is already recorded.")
            duplicate = db.execute(
                """SELECT * FROM source_files WHERE series=? AND kind=? AND sha256=?
                   ORDER BY created_utc DESC LIMIT 1""",
                (row["series"], row["kind"], row["sha256"]),
            ).fetchone()
            if duplicate:
                return "duplicate", dict(zip(columns, duplicate, strict=True))
            db.execute(
                """INSERT INTO source_files
                   (id,series,source_ref,kind,filename,relative_path,sha256,size,pages,status,error_code,indexed,created_utc,updated_utc)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                tuple(row[key] for key in (
                    "id", "series", "source_ref", "kind", "filename", "relative_path", "sha256", "size",
                    "pages", "status", "error_code", "indexed", "created_utc", "updated_utc",
                )),
            )
            return "uploaded", None

    def get(self, source_id: str) -> dict[str, Any] | None:
        if not _ID.fullmatch(source_id) or not self.path.is_file():
            return None
        with closing(sqlite3.connect(self.path, timeout=2)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM source_files WHERE id=?", (source_id,)).fetchone()
        return dict(row) if row else None

    def list(self, series: str) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        with closing(sqlite3.connect(self.path, timeout=2)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT * FROM source_files WHERE series=? ORDER BY created_utc,filename", (series,)
            ).fetchall()
        return [dict(row) for row in rows]

    def update(self, source_id: str, **fields: Any) -> None:
        allowed = {"relative_path", "status", "error_code", "indexed"}
        if not fields or set(fields) - allowed:
            raise ValueError("invalid source record update")
        values = {**fields, "updated_utc": _now()}
        assignment = ",".join(f"{key}=?" for key in values)
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute(f"UPDATE source_files SET {assignment} WHERE id=?", (*values.values(), source_id))


def validate_pdf(path: Path) -> tuple[int, str]:
    if path.stat().st_size < 8:
        raise SourceError("INVALID_PDF", "The file is not a readable PDF.")
    with path.open("rb") as stream:
        if stream.read(5) != b"%PDF-":
            raise SourceError("INVALID_PDF", "The file does not start with a PDF signature.")
    try:
        import pymupdf
    except ImportError as exc:
        raise SourceError("PDF_ENGINE_UNAVAILABLE", "PDF support is unavailable in this installation.") from exc
    pages, needs_pass = _pdf_info(pymupdf, path)
    if pages is None:
        raise SourceError("INVALID_PDF", "The PDF could not be opened.")
    if needs_pass:
        raise SourceError("ENCRYPTED_PDF", "Password-protected PDFs are not supported.")
    if pages < 1:
        raise SourceError("INVALID_PDF", "The PDF has no pages.")
    if pages > MAX_PDF_PAGES:
        raise SourceError("TOO_MANY_PAGES", f"PDF exceeds the {MAX_PDF_PAGES}-page limit.")
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    digest = hasher.hexdigest()
    return pages, digest


def _pdf_info(pymupdf: Any, path: Path) -> tuple[int | None, bool]:
    try:
        with pymupdf.open(path, filetype="pdf") as document:
            return document.page_count, bool(document.needs_pass)
    except (RuntimeError, ValueError, OSError):
        return None, False


def source_record(
    series: str, source_ref: str, kind: str, filename: str, rel: str, size: int, pages: int, digest: str
) -> dict[str, Any]:
    source_id = uuid.uuid4().hex
    now = _now()
    return {
        "id": source_id,
        "series": series,
        "source_ref": source_ref,
        "kind": kind,
        "filename": filename,
        "relative_path": rel,
        "sha256": digest,
        "size": size,
        "pages": pages,
        "status": "uploaded",
        "error_code": None,
        "indexed": 0,
        "created_utc": now,
        "updated_utc": now,
    }


def public_source(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "series": row["series"],
        "kind": row["kind"],
        "name": row["filename"],
        "size": row["size"],
        "pages": row["pages"],
        "status": row["status"],
        "indexed": bool(row["indexed"]),
        "path": row["relative_path"],
        "error_code": row["error_code"],
    }


def list_sources(project: Project, series_key: str, store: SourceStore) -> list[dict[str, Any]]:
    series, mapping = source_mapping(project, series_key)
    output: dict[tuple[str, str], dict[str, Any]] = {}
    source_root = series.sources_root.resolve()
    subject = source_root.joinpath(*(mapping[key] for key in ("exam", "class", "paper", "subject")))
    current = series.sources_root
    unsafe_mapping = current.is_symlink()
    for part in mapping.values():
        current = current / part
        unsafe_mapping = unsafe_mapping or current.is_symlink()
    if not unsafe_mapping and subject.resolve().is_relative_to(source_root) and subject.is_dir():
        index_path = subject / "index.json"
        indexed: dict[str, dict[str, Any]] = {}
        if index_path.is_file() and not index_path.is_symlink():
            try:
                data = json.loads(index_path.read_text(encoding="utf-8"))
                for document in data.get("documents", []):
                    if isinstance(document, dict) and isinstance(document.get("path"), str):
                        indexed[document["path"]] = document
            except (OSError, ValueError, TypeError):
                indexed = {}
        for kind in FOLDERS:
            folder = subject / kind
            if folder.is_symlink() or not folder.is_dir() or not folder.resolve().is_relative_to(source_root):
                continue
            for path in folder.glob("*.pdf"):
                if path.is_symlink() or not path.is_file():
                    continue
                rel = path.relative_to(subject).as_posix()
                index_row = indexed.get(rel)
                is_indexed = bool(index_row and index_row.get("sha256") == sha256_file(path))
                item = {
                    "id": None, "series": series_key, "kind": kind, "name": path.name,
                    "size": path.stat().st_size,
                    "pages": len(index_row.get("pages", [])) if isinstance(index_row, dict) else None,
                    "status": "ready" if is_indexed else "uploaded",
                    "indexed": is_indexed,
                    "path": f"{series.sources_ref}/{rel}",
                    "error_code": None,
                }
                output[(kind, path.name)] = item
    for row in store.list(series_key):
        if row["status"] in {"ready", "duplicate"} and row["indexed"]:
            continue
        output[(row["kind"], row["filename"])] = public_source(row)
    return sorted(output.values(), key=lambda item: (item["kind"], item["name"].casefold()))
