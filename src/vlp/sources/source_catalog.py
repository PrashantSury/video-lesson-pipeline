"""Unified SQLite source catalog, provenance, resource relationships, and crash-safe promotion.

D21 keeps static examination definitions authoritative in YAML while storing dynamic source
metadata, relative storage references, multi-scope associations, provenance events, and
resource relationships in SQLite. Filesystem bytes live under ``sources_root``; SQLite tracks
two-phase promotion intents so interrupted promotions can be reconciled without duplicate files
or silent overwrites.
"""

from __future__ import annotations

import json
import re
import sqlite3
import tempfile
import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from filelock import FileLock, Timeout

from vlp.sources.source_destinations import SUBJECT_KINDS, Destination, validate_relative_path
from vlp.util import now_iso, replace_with_retry, sha256_file

SCOPES = ("exam", "level", "stage", "paper", "subject", "board")
RESOURCE_TYPES = frozenset(SUBJECT_KINDS | {"educational-references"})
INGESTION_METHODS = ("fetch", "dashboard_upload", "cli_ingest", "board_fetch", "manual", "migration")
AUTHORITIES = ("exam_authority", "textbook_board", "supplementary_approved", "user_upload", "unverified", "unknown")
VERIFICATION_STATUSES = ("unverified", "verified", "rejected", "needs_review")
CLASSIFICATION_STATUSES = ("staged", "classified", "ambiguous", "conflict", "failed")
INDEXING_STATUSES = ("pending", "indexed", "failed", "stale")
RELATIONSHIP_TYPES = (
    "answers_for",
    "solutions_for",
    "supersedes",
    "shared_with",
    "derived_from",
    "references",
)
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_SOURCE_ID = re.compile(r"^[0-9a-f]{32}$")
_YEAR_MIN, _YEAR_MAX = 1000, 9999


class CatalogError(ValueError):
    """Invalid catalog input, schema mismatch, or unsafe source state."""


class CatalogBusy(CatalogError):
    """Another writer holds the source catalog lock or SQLite write lock."""


class CatalogConflict(CatalogError):
    """A different PDF already occupies the target destination."""

    def __init__(self, message: str, *, target_relative_path: str, existing_sha256: str | None = None):
        super().__init__(message)
        self.target_relative_path = target_relative_path
        self.existing_sha256 = existing_sha256


_MIGRATIONS = (
    (
        """CREATE TABLE sources (
            source_id TEXT PRIMARY KEY,
            sha256 TEXT NOT NULL UNIQUE,
            relative_path TEXT NOT NULL UNIQUE,
            original_filename TEXT NOT NULL,
            resource_type TEXT NOT NULL,
            resource_scope TEXT NOT NULL,
            exam TEXT,
            level TEXT,
            stage TEXT,
            paper TEXT,
            medium TEXT,
            exam_year INTEGER,
            academic_year TEXT,
            set_id TEXT,
            version TEXT,
            ingestion_method TEXT NOT NULL,
            source_authority TEXT NOT NULL,
            verification_status TEXT NOT NULL,
            classification_status TEXT NOT NULL,
            indexing_status TEXT NOT NULL,
            created_utc TEXT NOT NULL,
            updated_utc TEXT NOT NULL
        )""",
        """CREATE TABLE source_scopes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_id TEXT NOT NULL REFERENCES sources(source_id) ON DELETE CASCADE,
            scope TEXT NOT NULL,
            exam TEXT NOT NULL DEFAULT '',
            level TEXT NOT NULL DEFAULT '',
            stage TEXT NOT NULL DEFAULT '',
            paper TEXT NOT NULL DEFAULT '',
            subject TEXT NOT NULL DEFAULT '',
            resource_type TEXT NOT NULL,
            medium TEXT NOT NULL DEFAULT '',
            exam_year INTEGER,
            academic_year TEXT NOT NULL DEFAULT '',
            set_id TEXT NOT NULL DEFAULT '',
            version TEXT NOT NULL DEFAULT '',
            created_utc TEXT NOT NULL,
            UNIQUE(source_id, scope, exam, level, stage, paper, subject, resource_type, medium, set_id, version)
        )""",
        "CREATE INDEX idx_source_scopes_lookup ON source_scopes(exam, level, paper, subject, resource_type)",
        """CREATE TABLE source_provenance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_id TEXT NOT NULL REFERENCES sources(source_id) ON DELETE CASCADE,
            ingestion_method TEXT NOT NULL,
            source_authority TEXT NOT NULL,
            channel_ref TEXT NOT NULL DEFAULT '',
            source_url TEXT NOT NULL DEFAULT '',
            decision TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            observed_sha256 TEXT NOT NULL,
            created_utc TEXT NOT NULL
        )""",
        "CREATE INDEX idx_source_provenance_source ON source_provenance(source_id, id)",
        """CREATE TABLE source_relationships (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            from_source_id TEXT NOT NULL REFERENCES sources(source_id) ON DELETE CASCADE,
            to_source_id TEXT NOT NULL REFERENCES sources(source_id) ON DELETE CASCADE,
            relationship TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_utc TEXT NOT NULL,
            CHECK(from_source_id != to_source_id),
            UNIQUE(from_source_id, to_source_id, relationship)
        )""",
        "CREATE INDEX idx_source_relationships_to ON source_relationships(to_source_id, relationship)",
        """CREATE TABLE source_promotions (
            id TEXT PRIMARY KEY,
            source_id TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            staging_path TEXT NOT NULL,
            target_relative_path TEXT NOT NULL,
            state TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_utc TEXT NOT NULL,
            updated_utc TEXT NOT NULL
        )""",
    ),
)


@dataclass(frozen=True)
class ScopeSpec:
    """One applicability association between a physical source file and an exam/subject context."""

    scope: str
    resource_type: str
    exam: str | None = None
    level: str | None = None
    stage: str | None = None
    paper: str | None = None
    subject: str | None = None
    medium: str | None = None
    exam_year: int | None = None
    academic_year: str | None = None
    set_id: str | None = None
    version: str | None = None


@dataclass(frozen=True)
class ProvenanceInput:
    """Origin and ingestion event recorded for a source file."""

    ingestion_method: str
    source_authority: str = "unverified"
    channel_ref: str = ""
    source_url: str = ""
    decision: str = "filed"
    reason: str = ""


@dataclass(frozen=True)
class PromotionResult:
    """Result of promoting and registering a file into the source catalog."""

    source_id: str
    outcome: str  # "filed" | "duplicate" | "reconciled"
    relative_path: str
    sha256: str
    source: dict[str, Any]


def _check_enum(value: str, allowed: Sequence[str] | frozenset[str], field: str) -> str:
    if value not in allowed:
        raise CatalogError(f"Invalid {field}: {value!r}")
    return value


def _check_text(value: str | None, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise CatalogError(f"Invalid {field}: expected non-empty text")
    return value


def _check_year(value: int | None) -> int | None:
    if value is not None and (type(value) is not int or not _YEAR_MIN <= value <= _YEAR_MAX):
        raise CatalogError(f"Invalid exam_year: {value!r}")
    return value


def _check_digest(digest: str) -> str:
    if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
        raise CatalogError("Expected lowercase 64-char SHA-256 hex digest")
    return digest


def _validate_scope(spec: ScopeSpec) -> ScopeSpec:
    _check_enum(spec.scope, SCOPES, "resource_scope")
    _check_enum(spec.resource_type, RESOURCE_TYPES, "resource_type")
    if spec.scope == "subject" and not spec.subject:
        raise CatalogError("Subject scope requires subject")
    return ScopeSpec(
        scope=spec.scope,
        resource_type=spec.resource_type,
        exam=_check_text(spec.exam, "exam"),
        level=_check_text(spec.level, "level"),
        stage=_check_text(spec.stage, "stage"),
        paper=_check_text(spec.paper, "paper"),
        subject=_check_text(spec.subject, "subject"),
        medium=_check_text(spec.medium, "medium"),
        exam_year=_check_year(spec.exam_year),
        academic_year=_check_text(spec.academic_year, "academic_year"),
        set_id=_check_text(spec.set_id, "set_id"),
        version=_check_text(spec.version, "version"),
    )


def _validate_provenance(prov: ProvenanceInput) -> ProvenanceInput:
    _check_enum(prov.ingestion_method, INGESTION_METHODS, "ingestion_method")
    _check_enum(prov.source_authority, AUTHORITIES, "source_authority")
    if not prov.decision or not prov.decision.strip():
        raise CatalogError("Provenance decision is required")
    return prov


def _normalize_scopes(primary: ScopeSpec, scopes: Sequence[ScopeSpec] | None) -> list[ScopeSpec]:
    items = [_validate_scope(primary)]
    for extra in scopes or ():
        items.append(_validate_scope(extra))
    deduped: list[ScopeSpec] = []
    seen: set[ScopeSpec] = set()
    for item in items:
        if item not in seen:
            seen.add(item)
            deduped.append(item)
    return deduped


def scopes_from_destination(
    dest: Destination,
    *,
    scope: str,
    resource_type: str,
    exam: str | None = None,
    level: str | None = None,
    stage: str | None = None,
    paper: str | None = None,
    medium: str | None = None,
    exam_year: int | None = None,
    academic_year: str | None = None,
    set_id: str | None = None,
    version: str | None = None,
) -> tuple[ScopeSpec, list[ScopeSpec]]:
    """Build primary + per-subject ScopeSpec objects from a planned Destination."""
    primary = ScopeSpec(
        scope=scope,
        resource_type=resource_type,
        exam=exam,
        level=level,
        stage=stage,
        paper=paper,
        subject=dest.subjects[0] if len(dest.subjects) == 1 else None,
        medium=medium,
        exam_year=exam_year,
        academic_year=academic_year,
        set_id=set_id,
        version=version,
    )
    extra = [
        ScopeSpec(
            scope=scope,
            resource_type=resource_type,
            exam=exam,
            level=level,
            stage=stage,
            paper=paper,
            subject=subject,
            medium=medium,
            exam_year=exam_year,
            academic_year=academic_year,
            set_id=set_id,
            version=version,
        )
        for subject in dest.subjects
    ]
    return primary, extra


class SourceCatalog:
    """SQLite-backed unified catalog over files stored under ``sources_root``."""

    def __init__(
        self,
        db_path: Path,
        sources_root: Path,
        *,
        create: bool = True,
        clock: Callable[[], str] = now_iso,
        timeout: float = 5.0,
    ):
        self.db_path = db_path
        self.sources_root = sources_root
        self.clock = clock
        self.timeout = timeout
        if not create:
            if db_path.is_file():
                with self._tx(write=False) as db:
                    versions = [row[0] for row in db.execute("SELECT version FROM migrations ORDER BY version")]
                    if versions != list(range(1, len(_MIGRATIONS) + 1)):
                        raise CatalogError("Unsupported source catalog schema version")
            return
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._tx(write=True) as db:
            db.execute("CREATE TABLE IF NOT EXISTS migrations (version INTEGER PRIMARY KEY, applied_utc TEXT NOT NULL)")
            versions = [row[0] for row in db.execute("SELECT version FROM migrations ORDER BY version")]
            if len(versions) > len(_MIGRATIONS) or versions != list(range(1, len(versions) + 1)):
                raise CatalogError("Unsupported source catalog schema version")
            for idx in range(len(versions), len(_MIGRATIONS)):
                for sql in _MIGRATIONS[idx]:
                    db.execute(sql)
                db.execute("INSERT INTO migrations VALUES (?, ?)", (idx + 1, self.clock()))

    @contextmanager
    def _file_lock(self) -> Iterator[None]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        lock = FileLock(str(self.db_path) + ".lock", timeout=self.timeout)
        try:
            with lock:
                yield
        except Timeout as exc:
            raise CatalogBusy("Source catalog is busy; retry shortly.") from exc

    @contextmanager
    def _tx(self, *, write: bool = True) -> Iterator[sqlite3.Connection]:
        if not write and not self.db_path.is_file():
            raise FileNotFoundError(self.db_path)
        try:
            uri_mode = "?mode=ro" if not write else ""
            conn = sqlite3.connect(
                self.db_path.resolve().as_uri() + uri_mode if not write else self.db_path,
                uri=not write,
                timeout=self.timeout,
            )
            with closing(conn) as db, db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys = ON")
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise CatalogBusy("Source catalog database is busy; retry shortly.") from exc
            raise

    def _decode_source(self, db: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        scopes = db.execute(
            "SELECT * FROM source_scopes WHERE source_id=? ORDER BY id",
            (item["source_id"],),
        ).fetchall()
        provenance = db.execute(
            "SELECT * FROM source_provenance WHERE source_id=? ORDER BY id",
            (item["source_id"],),
        ).fetchall()
        item["scopes"] = [dict(s) for s in scopes]
        item["provenance"] = [dict(p) for p in provenance]
        item["subjects"] = sorted({s["subject"] for s in item["scopes"] if s["subject"]})
        return item

    def get(self, source_id: str) -> dict[str, Any] | None:
        if not isinstance(source_id, str) or not _SOURCE_ID.fullmatch(source_id) or not self.db_path.is_file():
            return None
        with self._tx(write=False) as db:
            row = db.execute("SELECT * FROM sources WHERE source_id=?", (source_id,)).fetchone()
            return self._decode_source(db, row) if row else None

    def get_by_sha256(self, digest: str) -> dict[str, Any] | None:
        _check_digest(digest)
        if not self.db_path.is_file():
            return None
        with self._tx(write=False) as db:
            row = db.execute("SELECT * FROM sources WHERE sha256=?", (digest,)).fetchone()
            return self._decode_source(db, row) if row else None

    def get_by_path(self, relative_path: Path | str) -> dict[str, Any] | None:
        rel = Path(relative_path).as_posix()
        if not self.db_path.is_file():
            return None
        with self._tx(write=False) as db:
            row = db.execute("SELECT * FROM sources WHERE relative_path=?", (rel,)).fetchone()
            return self._decode_source(db, row) if row else None

    def query(
        self,
        *,
        exam: str | None = None,
        level: str | None = None,
        stage: str | None = None,
        paper: str | None = None,
        subject: str | None = None,
        resource_type: str | None = None,
        scope: str | None = None,
        medium: str | None = None,
        exam_year: int | None = None,
        academic_year: str | None = None,
        set_id: str | None = None,
        version: str | None = None,
        source_authority: str | None = None,
        ingestion_method: str | None = None,
        verification_status: str | None = None,
        classification_status: str | None = None,
        indexing_status: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return matching catalog entries (joined with scopes without duplicating physical files)."""
        if not self.db_path.is_file():
            return []
        clauses: list[str] = []
        params: list[Any] = []
        scope_filters = {
            "sc.scope": scope,
            "sc.exam": exam,
            "sc.level": level,
            "sc.stage": stage,
            "sc.paper": paper,
            "sc.subject": subject,
            "sc.resource_type": resource_type,
            "sc.medium": medium,
            "sc.exam_year": exam_year,
            "sc.academic_year": academic_year,
            "sc.set_id": set_id,
            "sc.version": version,
        }
        source_filters = {
            "s.source_authority": source_authority,
            "s.ingestion_method": ingestion_method,
            "s.verification_status": verification_status,
            "s.classification_status": classification_status,
            "s.indexing_status": indexing_status,
        }
        use_scope = any(v is not None for v in scope_filters.values())
        for col, val in scope_filters.items():
            if val is not None:
                clauses.append(f"{col}=?")
                params.append(val)
        for col, val in source_filters.items():
            if val is not None:
                clauses.append(f"{col}=?")
                params.append(val)
        join_sql = "JOIN source_scopes sc ON sc.source_id = s.source_id" if use_scope else ""
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = f"SELECT DISTINCT s.* FROM sources s {join_sql} {where_sql} ORDER BY s.created_utc, s.relative_path"
        with self._tx(write=False) as db:
            rows = db.execute(sql, params).fetchall()
            return [self._decode_source(db, row) for row in rows]

    def register_existing(
        self,
        relative_path: Path | str,
        *,
        original_filename: str,
        primary_scope: ScopeSpec,
        scopes: Sequence[ScopeSpec] | None = None,
        provenance: ProvenanceInput,
        verification_status: str = "unverified",
        classification_status: str = "classified",
        indexing_status: str = "pending",
    ) -> PromotionResult:
        """Register an already-stored file under sources_root (deduplicating by SHA-256)."""
        target = validate_relative_path(self.sources_root, relative_path)
        if not target.is_file():
            raise CatalogError(f"Source file does not exist: {relative_path}")
        digest = sha256_file(target)
        rel_posix = target.relative_to(self.sources_root).as_posix()
        _check_enum(verification_status, VERIFICATION_STATUSES, "verification_status")
        _check_enum(classification_status, CLASSIFICATION_STATUSES, "classification_status")
        _check_enum(indexing_status, INDEXING_STATUSES, "indexing_status")
        primary = _validate_scope(primary_scope)
        all_scopes = _normalize_scopes(primary, scopes)
        prov = _validate_provenance(provenance)
        with self._file_lock():
            self._reconcile_locked()
            with self._tx(write=True) as db:
                return self._upsert_committed(
                    db,
                    source_id=uuid.uuid4().hex,
                    digest=digest,
                    rel_posix=rel_posix,
                    original_filename=original_filename,
                    primary=primary,
                    all_scopes=all_scopes,
                    prov=prov,
                    verification_status=verification_status,
                    classification_status=classification_status,
                    indexing_status=indexing_status,
                )

    def promote_and_register(
        self,
        staging_path: Path,
        destination: Destination | Path | str,
        *,
        original_filename: str | None = None,
        primary_scope: ScopeSpec,
        scopes: Sequence[ScopeSpec] | None = None,
        provenance: ProvenanceInput,
        verification_status: str = "unverified",
        classification_status: str = "classified",
        indexing_status: str = "pending",
        keep_staged: bool = False,
    ) -> PromotionResult:
        """Atomically promote a staged PDF into sources_root and record catalog metadata + provenance."""
        staged = Path(staging_path)
        if staged.is_symlink() or not staged.is_file():
            raise CatalogError(f"Staged file missing or linked: {staging_path}")
        digest = sha256_file(staged)
        if isinstance(destination, Destination):
            rel_path = destination.relative_path
            filename = original_filename or destination.original_filename
        else:
            rel_path = Path(destination)
            filename = original_filename or rel_path.name
        target = validate_relative_path(self.sources_root, rel_path)
        rel_posix = target.relative_to(self.sources_root).as_posix()
        _check_enum(verification_status, VERIFICATION_STATUSES, "verification_status")
        _check_enum(classification_status, CLASSIFICATION_STATUSES, "classification_status")
        _check_enum(indexing_status, INDEXING_STATUSES, "indexing_status")
        primary = _validate_scope(primary_scope)
        all_scopes = _normalize_scopes(primary, scopes)
        prov = _validate_provenance(provenance)

        restored = False
        with self._file_lock():
            self._reconcile_locked()
            # Fast path: byte-identical file already committed and present on disk.
            with self._tx(write=True) as db:
                existing = db.execute("SELECT * FROM sources WHERE sha256=?", (digest,)).fetchone()
                if existing is not None:
                    existing_target = validate_relative_path(self.sources_root, existing["relative_path"])
                    if existing_target.is_file() and sha256_file(existing_target) == digest:
                        res = self._record_duplicate(db, existing, all_scopes, prov, digest)
                        if not keep_staged and staged.resolve() != existing_target.resolve():
                            staged.unlink(missing_ok=True)
                        return res
                    # Existing record lost its file on disk: restore it at its canonical path and mark filed.
                    rel_posix = existing["relative_path"]
                    target = existing_target
                    restored = True
            if target.exists():
                existing_sha = sha256_file(target) if target.is_file() else None
                if existing_sha == digest:
                    with self._tx(write=True) as db:
                        return self._upsert_committed(
                            db,
                            source_id=uuid.uuid4().hex,
                            digest=digest,
                            rel_posix=rel_posix,
                            original_filename=filename,
                            primary=primary,
                            all_scopes=all_scopes,
                            prov=ProvenanceInput(
                                ingestion_method=prov.ingestion_method,
                                source_authority=prov.source_authority,
                                channel_ref=prov.channel_ref,
                                source_url=prov.source_url,
                                decision="duplicate",
                                reason=prov.reason or "identical file already at destination",
                            ),
                            verification_status=verification_status,
                            classification_status=classification_status,
                            indexing_status=indexing_status,
                        )
                raise CatalogConflict(
                    f"Destination already contains a different file: {rel_posix}",
                    target_relative_path=rel_posix,
                    existing_sha256=existing_sha,
                )
            promo_id, source_id = self._begin_promotion(
                digest=digest,
                staging_path=staged,
                rel_posix=rel_posix,
                filename=filename,
                primary=primary,
                all_scopes=all_scopes,
                prov=prov,
                verification_status=verification_status,
                classification_status=classification_status,
                indexing_status=indexing_status,
            )
            self._move_to_target(staged, target, digest=digest, keep_staged=keep_staged)
            return self._commit_promotion(promo_id, source_id=source_id, restored=restored)

    def _begin_promotion(
        self,
        *,
        digest: str,
        staging_path: Path,
        rel_posix: str,
        filename: str,
        primary: ScopeSpec,
        all_scopes: list[ScopeSpec],
        prov: ProvenanceInput,
        verification_status: str,
        classification_status: str,
        indexing_status: str,
    ) -> tuple[str, str]:
        promo_id = uuid.uuid4().hex
        source_id = uuid.uuid4().hex
        now = self.clock()
        payload = {
            "original_filename": filename,
            "primary": primary.__dict__,
            "scopes": [item.__dict__ for item in all_scopes],
            "provenance": prov.__dict__,
            "verification_status": verification_status,
            "classification_status": classification_status,
            "indexing_status": indexing_status,
        }
        with self._tx(write=True) as db:
            db.execute(
                """INSERT INTO source_promotions
                   (id, source_id, sha256, staging_path, target_relative_path, state, payload_json, created_utc, updated_utc)
                   VALUES (?, ?, ?, ?, ?, 'promoting', ?, ?, ?)""",
                (
                    promo_id,
                    source_id,
                    digest,
                    str(staging_path),
                    rel_posix,
                    json.dumps(payload, ensure_ascii=False),
                    now,
                    now,
                ),
            )
        return promo_id, source_id

    def _move_to_target(self, staged: Path, target: Path, *, digest: str, keep_staged: bool) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        # Keep the exclusive temporary name short for deep Windows exam paths.
        tmp: Path | None = None
        try:
            with staged.open("rb") as src, tempfile.NamedTemporaryFile(
                dir=target.parent, prefix=".promote-", suffix=".part", delete=False,
            ) as dst:
                tmp = Path(dst.name)
                while chunk := src.read(1 << 20):
                    dst.write(chunk)
            if sha256_file(tmp) != digest:
                raise CatalogError("Staged file changed during promotion")
            replace_with_retry(tmp, target)
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
        if not keep_staged and staged.resolve() != target.resolve():
            staged.unlink(missing_ok=True)

    def _commit_promotion(
        self, promo_id: str, *, source_id: str | None = None, reconciled: bool = False, restored: bool = False,
    ) -> PromotionResult:
        with self._tx(write=True) as db:
            promo = db.execute("SELECT * FROM source_promotions WHERE id=?", (promo_id,)).fetchone()
            if promo is None:
                raise CatalogError(f"Unknown promotion intent {promo_id}")
            target = validate_relative_path(self.sources_root, promo["target_relative_path"])
            if not target.is_file() or sha256_file(target) != promo["sha256"]:
                raise CatalogError("Target file missing or digest mismatch before promotion commit")
            payload = json.loads(promo["payload_json"])
            primary = ScopeSpec(**payload["primary"])
            all_scopes = [ScopeSpec(**item) for item in payload["scopes"]]
            prov = ProvenanceInput(**payload["provenance"])
            res = self._upsert_committed(
                db,
                source_id=source_id or promo["source_id"],
                digest=promo["sha256"],
                rel_posix=promo["target_relative_path"],
                original_filename=payload["original_filename"],
                primary=primary,
                all_scopes=all_scopes,
                prov=prov,
                verification_status=payload["verification_status"],
                classification_status=payload["classification_status"],
                indexing_status=payload["indexing_status"],
                restored=restored,
            )
            if reconciled:
                self._append_provenance(
                    db,
                    res.source_id,
                    ProvenanceInput(
                        ingestion_method=prov.ingestion_method,
                        source_authority=prov.source_authority,
                        channel_ref=prov.channel_ref,
                        source_url=prov.source_url,
                        decision="reconciled",
                        reason="recovered interrupted promotion",
                    ),
                    promo["sha256"],
                )
                res = PromotionResult(
                    source_id=res.source_id,
                    outcome="reconciled",
                    relative_path=res.relative_path,
                    sha256=res.sha256,
                    source=self._decode_source(
                        db, db.execute("SELECT * FROM sources WHERE source_id=?", (res.source_id,)).fetchone()
                    ),
                )
            db.execute("DELETE FROM source_promotions WHERE id=?", (promo_id,))
            return res

    def _upsert_committed(
        self,
        db: sqlite3.Connection,
        *,
        source_id: str,
        digest: str,
        rel_posix: str,
        original_filename: str,
        primary: ScopeSpec,
        all_scopes: list[ScopeSpec],
        prov: ProvenanceInput,
        verification_status: str,
        classification_status: str,
        indexing_status: str,
        restored: bool = False,
    ) -> PromotionResult:
        existing = db.execute("SELECT * FROM sources WHERE sha256=?", (digest,)).fetchone()
        if existing is not None:
            res = self._record_duplicate(db, existing, all_scopes, prov, digest)
            if restored:
                return PromotionResult(res.source_id, "filed", res.relative_path, digest, res.source)
            return res
        by_path = db.execute("SELECT * FROM sources WHERE relative_path=?", (rel_posix,)).fetchone()
        if by_path is not None:
            raise CatalogConflict(
                f"Catalog path already bound to another digest: {rel_posix}",
                target_relative_path=rel_posix,
                existing_sha256=by_path["sha256"],
            )
        now = self.clock()
        db.execute(
            """INSERT INTO sources (
                source_id, sha256, relative_path, original_filename, resource_type, resource_scope,
                exam, level, stage, paper, medium, exam_year, academic_year, set_id, version,
                ingestion_method, source_authority, verification_status, classification_status,
                indexing_status, created_utc, updated_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                source_id,
                digest,
                rel_posix,
                original_filename,
                primary.resource_type,
                primary.scope,
                primary.exam,
                primary.level,
                primary.stage,
                primary.paper,
                primary.medium,
                primary.exam_year,
                primary.academic_year,
                primary.set_id,
                primary.version,
                prov.ingestion_method,
                prov.source_authority,
                verification_status,
                classification_status,
                indexing_status,
                now,
                now,
            ),
        )
        for item in all_scopes:
            self._insert_scope(db, source_id, item, now)
        self._append_provenance(db, source_id, prov, digest, now=now)
        row = db.execute("SELECT * FROM sources WHERE source_id=?", (source_id,)).fetchone()
        return PromotionResult(source_id, "filed", rel_posix, digest, self._decode_source(db, row))

    def _record_duplicate(
        self,
        db: sqlite3.Connection,
        existing: sqlite3.Row,
        all_scopes: list[ScopeSpec],
        prov: ProvenanceInput,
        digest: str,
    ) -> PromotionResult:
        now = self.clock()
        source_id = existing["source_id"]
        for item in all_scopes:
            self._insert_scope(db, source_id, item, now)
        dup_prov = ProvenanceInput(
            ingestion_method=prov.ingestion_method,
            source_authority=prov.source_authority,
            channel_ref=prov.channel_ref,
            source_url=prov.source_url,
            decision="duplicate" if prov.decision == "filed" else prov.decision,
            reason=prov.reason or "identical SHA-256 already cataloged",
        )
        self._append_provenance(db, source_id, dup_prov, digest, now=now)
        db.execute("UPDATE sources SET updated_utc=? WHERE source_id=?", (now, source_id))
        row = db.execute("SELECT * FROM sources WHERE source_id=?", (source_id,)).fetchone()
        return PromotionResult(source_id, "duplicate", existing["relative_path"], digest, self._decode_source(db, row))

    def _insert_scope(self, db: sqlite3.Connection, source_id: str, item: ScopeSpec, now: str) -> None:
        exists = db.execute(
            """SELECT 1 FROM source_scopes
               WHERE source_id=? AND scope=? AND exam=? AND level=? AND stage=? AND paper=?
                 AND subject=? AND resource_type=? AND medium=? AND exam_year IS ?
                 AND academic_year=? AND set_id=? AND version=?""",
            (
                source_id,
                item.scope,
                item.exam or "",
                item.level or "",
                item.stage or "",
                item.paper or "",
                item.subject or "",
                item.resource_type,
                item.medium or "",
                item.exam_year,
                item.academic_year or "",
                item.set_id or "",
                item.version or "",
            ),
        ).fetchone()
        if exists is not None:
            return
        db.execute(
            """INSERT INTO source_scopes (
                source_id, scope, exam, level, stage, paper, subject, resource_type,
                medium, exam_year, academic_year, set_id, version, created_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                source_id,
                item.scope,
                item.exam or "",
                item.level or "",
                item.stage or "",
                item.paper or "",
                item.subject or "",
                item.resource_type,
                item.medium or "",
                item.exam_year,
                item.academic_year or "",
                item.set_id or "",
                item.version or "",
                now,
            ),
        )

    def _append_provenance(
        self,
        db: sqlite3.Connection,
        source_id: str,
        prov: ProvenanceInput,
        digest: str,
        *,
        now: str | None = None,
    ) -> None:
        db.execute(
            """INSERT INTO source_provenance (
                source_id, ingestion_method, source_authority, channel_ref, source_url,
                decision, reason, observed_sha256, created_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                source_id,
                prov.ingestion_method,
                prov.source_authority,
                prov.channel_ref,
                prov.source_url,
                prov.decision,
                prov.reason,
                digest,
                now or self.clock(),
            ),
        )

    def reconcile(self) -> dict[str, list[str]]:
        """Recover or roll back any interrupted promotions left by an earlier crash."""
        if not self.db_path.is_file():
            return {"reconciled": [], "completed": [], "rolled_back": [], "conflicts": []}
        with self._file_lock():
            return self._reconcile_locked()

    def _reconcile_locked(self) -> dict[str, list[str]]:
        summary: dict[str, list[str]] = {"reconciled": [], "completed": [], "rolled_back": [], "conflicts": []}
        with self._tx(write=False) as db:
            rows = db.execute("SELECT * FROM source_promotions WHERE state='promoting' ORDER BY created_utc").fetchall()
        for promo in rows:
            promo_id = promo["id"]
            rel_posix = promo["target_relative_path"]
            digest = promo["sha256"]
            staged = Path(promo["staging_path"])
            target = validate_relative_path(self.sources_root, rel_posix)
            if target.parent.is_dir():
                for leftover in target.parent.glob(".promote-*.part"):
                    if not leftover.is_symlink() and leftover.is_file():
                        leftover.unlink(missing_ok=True)
            if target.is_file():
                actual = sha256_file(target)
                if actual == digest:
                    res = self._commit_promotion(promo_id, reconciled=True)
                    if not staged.is_symlink() and staged.is_file() and staged.resolve() != target.resolve():
                        staged.unlink(missing_ok=True)
                    summary["reconciled"].append(res.source_id)
                else:
                    with self._tx(write=True) as db:
                        db.execute(
                            "UPDATE source_promotions SET state='aborted', updated_utc=? WHERE id=?",
                            (self.clock(), promo_id),
                        )
                    summary["conflicts"].append(rel_posix)
                continue
            if not staged.is_symlink() and staged.is_file() and sha256_file(staged) == digest:
                self._move_to_target(staged, target, digest=digest, keep_staged=False)
                res = self._commit_promotion(promo_id, reconciled=True)
                summary["completed"].append(res.source_id)
            else:
                with self._tx(write=True) as db:
                    db.execute("DELETE FROM source_promotions WHERE id=?", (promo_id,))
                summary["rolled_back"].append(promo_id)
        return summary

    def add_relationship(
        self, from_source_id: str, to_source_id: str, relationship: str, *, note: str = ""
    ) -> dict[str, Any]:
        _check_enum(relationship, RELATIONSHIP_TYPES, "relationship")
        if from_source_id == to_source_id:
            raise CatalogError("A source cannot relate to itself")
        now = self.clock()
        with self._file_lock(), self._tx(write=True) as db:
            for sid in (from_source_id, to_source_id):
                if db.execute("SELECT 1 FROM sources WHERE source_id=?", (sid,)).fetchone() is None:
                    raise CatalogError(f"Unknown source_id: {sid}")
            db.execute(
                """INSERT OR IGNORE INTO source_relationships
                   (from_source_id, to_source_id, relationship, note, created_utc)
                   VALUES (?, ?, ?, ?, ?)""",
                (from_source_id, to_source_id, relationship, note, now),
            )
            row = db.execute(
                """SELECT * FROM source_relationships
                   WHERE from_source_id=? AND to_source_id=? AND relationship=?""",
                (from_source_id, to_source_id, relationship),
            ).fetchone()
            return dict(row)

    def relationships_for(self, source_id: str) -> list[dict[str, Any]]:
        if not self.db_path.is_file():
            return []
        with self._tx(write=False) as db:
            rows = db.execute(
                """SELECT * FROM source_relationships
                   WHERE from_source_id=? OR to_source_id=? ORDER BY id""",
                (source_id, source_id),
            ).fetchall()
            return [dict(row) for row in rows]

    def update_status(
        self,
        source_id: str,
        *,
        verification_status: str | None = None,
        classification_status: str | None = None,
        indexing_status: str | None = None,
    ) -> dict[str, Any]:
        fields: dict[str, Any] = {}
        if verification_status is not None:
            fields["verification_status"] = _check_enum(
                verification_status, VERIFICATION_STATUSES, "verification_status"
            )
        if classification_status is not None:
            fields["classification_status"] = _check_enum(
                classification_status, CLASSIFICATION_STATUSES, "classification_status"
            )
        if indexing_status is not None:
            fields["indexing_status"] = _check_enum(indexing_status, INDEXING_STATUSES, "indexing_status")
        if not fields:
            raise CatalogError("No status fields supplied")
        fields["updated_utc"] = self.clock()
        sql = ",".join(f"{k}=?" for k in fields)
        with self._file_lock(), self._tx(write=True) as db:
            cur = db.execute(f"UPDATE sources SET {sql} WHERE source_id=?", (*fields.values(), source_id))
            if cur.rowcount == 0:
                raise CatalogError(f"Unknown source_id: {source_id}")
            row = db.execute("SELECT * FROM sources WHERE source_id=?", (source_id,)).fetchone()
            return self._decode_source(db, row)

    def check_consistency(self) -> dict[str, list[dict[str, Any]]]:
        """Inspect catalog integrity against files under sources_root without mutating anything."""
        issues: dict[str, list[dict[str, Any]]] = {
            "missing_files": [],
            "digest_mismatches": [],
            "pending_promotions": [],
        }
        if not self.db_path.is_file():
            return issues
        with self._tx(write=False) as db:
            sources = db.execute("SELECT source_id, relative_path, sha256 FROM sources ORDER BY relative_path").fetchall()
            promos = db.execute(
                "SELECT id, source_id, target_relative_path, state FROM source_promotions ORDER BY created_utc"
            ).fetchall()
        for row in promos:
            issues["pending_promotions"].append(dict(row))
        for row in sources:
            rel = row["relative_path"]
            try:
                path = validate_relative_path(self.sources_root, rel)
            except ValueError as exc:
                issues["missing_files"].append({"source_id": row["source_id"], "relative_path": rel, "error": str(exc)})
                continue
            if not path.is_file():
                issues["missing_files"].append({"source_id": row["source_id"], "relative_path": rel})
                continue
            actual = sha256_file(path)
            if actual != row["sha256"]:
                issues["digest_mismatches"].append(
                    {
                        "source_id": row["source_id"],
                        "relative_path": rel,
                        "expected_sha256": row["sha256"],
                        "actual_sha256": actual,
                    }
                )
        return issues
