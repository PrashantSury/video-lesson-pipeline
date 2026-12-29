"""In-place, dry-runnable, idempotent migration of legacy sources/ into SourceCatalog.

Never moves, renames, overwrites or deletes source PDFs, lesson JSON, series YAML,
existing index.json files or human-owned verification files.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vlp.sources.ingest import detect_medium, detect_set, detect_year
from vlp.sources.source_catalog import ProvenanceInput, ScopeSpec, SourceCatalog
from vlp.sources.source_destinations import SUBJECT_KINDS, validate_relative_path
from vlp.sources.sources import index_home
from vlp.util import now_iso, read_json, replace_with_retry, sha256_file

_EXCLUDED_TOP = {"inbox"}
_SCOPE_KEYS = (
    "scope",
    "resource_type",
    "exam",
    "level",
    "stage",
    "paper",
    "subject",
    "medium",
    "exam_year",
    "academic_year",
    "set_id",
    "version",
)


@dataclass(frozen=True)
class MigrationEntry:
    relative_path: str
    sha256: str
    size: int
    scope: str
    resource_type: str
    exam: str | None = None
    level: str | None = None
    stage: str | None = None
    paper: str | None = None
    subject: str | None = None
    medium: str | None = None
    exam_year: int | None = None
    set_id: str | None = None
    version: str | None = None
    index_owner: str | None = None
    indexed: bool = False
    action: str = "register"  # register | merge_scope | already_registered | conflict | skip
    existing_source_id: str = ""
    reason: str = ""

    def scope_spec(self) -> ScopeSpec:
        return ScopeSpec(
            scope=self.scope,
            resource_type=self.resource_type,
            exam=self.exam,
            level=self.level,
            stage=self.stage,
            paper=self.paper,
            subject=self.subject,
            medium=self.medium,
            exam_year=self.exam_year,
            set_id=self.set_id,
            version=self.version,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "relative_path": self.relative_path,
            "sha256": self.sha256,
            "size": self.size,
            "scope": self.scope,
            "resource_type": self.resource_type,
            "exam": self.exam,
            "level": self.level,
            "stage": self.stage,
            "paper": self.paper,
            "subject": self.subject,
            "medium": self.medium,
            "exam_year": self.exam_year,
            "set_id": self.set_id,
            "version": self.version,
            "index_owner": self.index_owner,
            "indexed": self.indexed,
            "action": self.action,
            "existing_source_id": self.existing_source_id,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class MigrationPlan:
    sources_root: Path
    catalog_path: Path
    entries: tuple[MigrationEntry, ...]
    counts: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        return {
            "sources_root": str(self.sources_root),
            "catalog_path": str(self.catalog_path),
            "counts": dict(self.counts),
            "entries": [e.to_dict() for e in self.entries],
        }


@dataclass
class MigrationReport:
    run_id: str
    dry_run: bool
    backup_path: str | None
    plan: MigrationPlan
    applied: int = 0
    merged: int = 0
    unchanged: int = 0
    conflicts: list[dict[str, Any]] = field(default_factory=list)
    skipped: int = 0
    registered_ids: dict[str, str] = field(default_factory=dict)
    consistency: dict[str, list[dict[str, Any]]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "dry_run": self.dry_run,
            "backup_path": self.backup_path,
            "counts": dict(self.plan.counts),
            "applied": self.applied,
            "merged": self.merged,
            "unchanged": self.unchanged,
            "conflicts": self.conflicts,
            "skipped": self.skipped,
            "registered_ids": self.registered_ids,
            "consistency": self.consistency,
        }


def _parse_medium(stem: str) -> str | None:
    med = detect_medium(stem)
    if med:
        return med
    hit = re.search(r"(?:^|[\s_-])(marathi|english|hindi|urdu)(?:$|[\s_-])", stem.casefold())
    return hit.group(1) if hit else None


def _index_state(root: Path, file_path: Path, digest: str) -> tuple[str | None, bool]:
    try:
        owner = index_home(root, file_path)
        owner_rel = owner.relative_to(root).as_posix()
        index_path = validate_relative_path(root, owner.relative_to(root) / "index.json")
        if not index_path.is_file():
            return owner_rel, False
        data = read_json(index_path)
        rel_doc = file_path.relative_to(owner).as_posix()
        for doc in data.get("documents", []):
            if isinstance(doc, dict) and doc.get("path") == rel_doc and doc.get("sha256") == digest:
                return owner_rel, True
        return owner_rel, False
    except (OSError, ValueError, TypeError, KeyError):
        return None, False


def _scope_matches_existing(existing_scopes: list[dict[str, Any]], target: ScopeSpec) -> bool:
    want = {
        "scope": target.scope,
        "resource_type": target.resource_type,
        "exam": target.exam,
        "level": target.level,
        "stage": target.stage,
        "paper": target.paper,
        "subject": target.subject,
        "medium": target.medium,
        "exam_year": target.exam_year,
        "academic_year": target.academic_year,
        "set_id": target.set_id,
        "version": target.version,
    }
    return any(all(str(s.get(k) or "") == str(want[k] or "") for k in _SCOPE_KEYS) for s in existing_scopes)


def _discover_entry(root: Path, file_path: Path) -> MigrationEntry | None:
    rel = file_path.relative_to(root)
    parts = rel.parts
    if (
        len(parts) < 4
        or parts[0] in _EXCLUDED_TOP
        or any(p.startswith(".") or p == "web-research" for p in parts)
    ):
        return None
    rel_posix = rel.as_posix()
    try:
        checked = validate_relative_path(root, rel)
    except (OSError, ValueError) as exc:
        return MigrationEntry(
            relative_path=rel_posix,
            sha256="",
            size=0,
            scope="subject",
            resource_type="notes",
            action="skip",
            reason=f"unsafe_path: {exc}",
        )
    if not checked.is_file():
        return None
    digest = sha256_file(checked)
    size = checked.stat().st_size
    index_owner, is_indexed = _index_state(root, checked, digest)

    exam: str | None = None
    level: str | None = None
    paper: str | None = None
    subject: str | None = None
    medium: str | None = None
    exam_year: int | None = None
    set_id: str | None = None
    version: str | None = None
    scope = "subject"
    resource_type = ""

    if parts[0] == "boards":
        if len(parts) != 6:
            return MigrationEntry(
                relative_path=rel_posix,
                sha256=digest,
                size=size,
                scope="board",
                resource_type="books",
                index_owner=index_owner,
                indexed=is_indexed,
                action="skip",
                reason="unrecognized_board_layout",
            )
        scope = "board"
        level = parts[2]
        medium = parts[3]
        subject = parts[4]
        resource_type = "books"
    elif len(parts) >= 5:
        exam, level, paper = parts[0], parts[1], parts[2]
        if parts[3] in SUBJECT_KINDS:
            scope = "paper"
            resource_type = parts[3]
            meta_parts = parts[4:-1]
        elif parts[4] in SUBJECT_KINDS:
            scope = "subject"
            subject = parts[3]
            resource_type = parts[4]
            meta_parts = parts[5:-1]
        else:
            return MigrationEntry(
                relative_path=rel_posix,
                sha256=digest,
                size=size,
                scope="subject",
                resource_type="notes",
                exam=exam,
                level=level,
                paper=paper,
                index_owner=index_owner,
                indexed=is_indexed,
                action="skip",
                reason="unrecognized_resource_kind",
            )
        for comp in meta_parts:
            if comp.startswith("year-") and comp[5:].isdigit():
                exam_year = int(comp[5:])
            elif comp.startswith("medium-"):
                medium = comp[7:]
            elif comp.startswith("set-"):
                set_id = comp[4:]
            elif comp.startswith("version-"):
                version = comp[8:]
    else:
        return MigrationEntry(
            relative_path=rel_posix,
            sha256=digest,
            size=size,
            scope="subject",
            resource_type="notes",
            index_owner=index_owner,
            indexed=is_indexed,
            action="skip",
            reason="unrecognized_path_depth",
        )

    if exam_year is None:
        exam_year = detect_year(checked.stem)
    if set_id is None:
        set_id = detect_set(checked.stem)
    if medium is None:
        medium = _parse_medium(checked.stem)

    return MigrationEntry(
        relative_path=rel_posix,
        sha256=digest,
        size=size,
        scope=scope,
        resource_type=resource_type,
        exam=exam,
        level=level,
        paper=paper,
        subject=subject,
        medium=medium,
        exam_year=exam_year,
        set_id=set_id,
        version=version,
        index_owner=index_owner,
        indexed=is_indexed,
    )


def inventory_sources(root: Path) -> list[MigrationEntry]:
    """Read-only inventory of PDFs under sources/ in deterministic sorted order."""
    if not root.is_dir():
        return []
    discovered: list[MigrationEntry] = []
    for path in sorted(root.rglob("*"), key=lambda p: p.relative_to(root).as_posix()):
        if path.suffix.lower() != ".pdf":
            continue
        entry = _discover_entry(root, path)
        if entry is not None:
            discovered.append(entry)
    return discovered


def plan_migration(root: Path, catalog_path: Path) -> MigrationPlan:
    """Build a read-only migration plan without modifying sources/ or initializing SQLite."""
    catalog = SourceCatalog(catalog_path, root, create=False)
    raw_entries = inventory_sources(root)
    planned: list[MigrationEntry] = []
    counts: dict[str, int] = {}
    seen_sha: dict[str, str] = {}

    for entry in raw_entries:
        if entry.action == "skip":
            planned.append(entry)
            counts["skip"] = counts.get("skip", 0) + 1
            continue

        by_path = catalog.get_by_path(entry.relative_path)
        by_sha = catalog.get_by_sha256(entry.sha256)
        spec = entry.scope_spec()

        if by_path is not None and by_path["sha256"] != entry.sha256:
            resolved = MigrationEntry(
                **{**entry.__dict__, "action": "conflict", "existing_source_id": by_path["source_id"],
                   "reason": "path_digest_mismatch"}
            )
        elif by_sha is not None and by_sha["relative_path"] != entry.relative_path:
            resolved = MigrationEntry(
                **{**entry.__dict__, "action": "conflict", "existing_source_id": by_sha["source_id"],
                   "reason": f"duplicate_bytes_at_other_path: {by_sha['relative_path']}"}
            )
        elif by_sha is not None:
            if _scope_matches_existing(by_sha.get("scopes", []), spec):
                resolved = MigrationEntry(
                    **{**entry.__dict__, "action": "already_registered", "existing_source_id": by_sha["source_id"],
                       "reason": "already_catalogued"}
                )
            else:
                resolved = MigrationEntry(
                    **{**entry.__dict__, "action": "merge_scope", "existing_source_id": by_sha["source_id"],
                       "reason": "new_scope_for_existing_source"}
                )
        elif entry.sha256 in seen_sha and seen_sha[entry.sha256] != entry.relative_path:
            resolved = MigrationEntry(
                **{**entry.__dict__, "action": "conflict",
                   "reason": f"duplicate_bytes_in_legacy_tree: {seen_sha[entry.sha256]}"}
            )
        else:
            seen_sha[entry.sha256] = entry.relative_path
            resolved = MigrationEntry(**{**entry.__dict__, "action": "register"})

        planned.append(resolved)
        counts[resolved.action] = counts.get(resolved.action, 0) + 1

    return MigrationPlan(
        sources_root=root,
        catalog_path=catalog_path,
        entries=tuple(planned),
        counts=counts,
    )


def backup_catalog(catalog_path: Path, backup_dir: Path, run_id: str) -> Path | None:
    """Create a consistent SQLite backup snapshot before mutating an existing catalog."""
    if not catalog_path.is_file():
        return None
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / f"{catalog_path.stem}-{run_id}.sqlite"
    tmp = backup_dir / f".{catalog_path.stem}-{run_id}.part"
    with closing(sqlite3.connect(catalog_path, timeout=5)) as src, closing(sqlite3.connect(tmp, timeout=5)) as dst:
        src.backup(dst)
    replace_with_retry(tmp, target)
    return target


def rollback_migration(catalog_path: Path, backup_path: Path | None) -> bool:
    """Restore a pre-migration catalog backup, or remove a newly created catalog when none existed."""
    if backup_path is None:
        if catalog_path.is_file():
            catalog_path.unlink()
            return True
        return False
    if not backup_path.is_file():
        raise FileNotFoundError(f"Migration backup not found: {backup_path}")
    tmp = catalog_path.parent / f".restore-{uuid.uuid4().hex}.part"
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(backup_path, timeout=5)) as src, closing(sqlite3.connect(tmp, timeout=5)) as dst:
        src.backup(dst)
    replace_with_retry(tmp, catalog_path)
    return True


def apply_migration(
    root: Path,
    catalog_path: Path,
    *,
    dry_run: bool = False,
    backup_dir: Path | None = None,
    stop_after: int | None = None,
    fail_on_path: str | None = None,
) -> MigrationReport:
    """Register legacy sources in place into SourceCatalog with backup and rollback on error."""
    run_id = now_iso().replace(":", "").replace("-", "").replace("+", "_") + "-" + uuid.uuid4().hex[:8]
    plan = plan_migration(root, catalog_path)
    report = MigrationReport(run_id=run_id, dry_run=dry_run, backup_path=None, plan=plan)

    for entry in plan.entries:
        if entry.action == "conflict":
            report.conflicts.append(entry.to_dict())
        elif entry.action == "skip":
            report.skipped += 1
        elif entry.action == "already_registered":
            report.unchanged += 1
            report.registered_ids[entry.relative_path] = entry.existing_source_id

    if dry_run:
        return report

    catalog_existed = catalog_path.is_file()
    effective_backup_dir = backup_dir or (catalog_path.parent / "migration-backups")
    backup = backup_catalog(catalog_path, effective_backup_dir, run_id) if catalog_existed else None
    report.backup_path = str(backup) if backup is not None else None

    catalog = SourceCatalog(catalog_path, root, create=True)
    catalog.reconcile()

    written = 0
    try:
        for entry in plan.entries:
            if entry.action not in {"register", "merge_scope"}:
                continue
            if fail_on_path and entry.relative_path == fail_on_path:
                raise RuntimeError(f"Injected migration failure on {entry.relative_path}")
            if stop_after is not None and written >= stop_after:
                raise RuntimeError(f"Migration interrupted after {written} item(s)")
            spec = entry.scope_spec()
            res = catalog.register_existing(
                entry.relative_path,
                original_filename=Path(entry.relative_path).name,
                primary_scope=spec,
                scopes=[spec],
                provenance=ProvenanceInput(
                    ingestion_method="migration",
                    source_authority="unknown",
                    channel_ref=run_id,
                    decision="filed" if entry.action == "register" else "scope_merged",
                    reason="in-place legacy source migration",
                ),
                verification_status="unverified",
                indexing_status="indexed" if entry.indexed else "pending",
            )
            report.registered_ids[entry.relative_path] = res.source_id
            if entry.action == "register":
                report.applied += 1
            else:
                report.merged += 1
            written += 1
    except Exception:
        rollback_migration(catalog_path, backup)
        raise

    report.consistency = catalog.check_consistency()
    return report


def format_report(report: MigrationReport) -> str:
    """Human-readable summary for CLI output."""
    lines = [
        f"{'DRY RUN: no catalog writes or backups. ' if report.dry_run else ''}migration run {report.run_id}",
        f"  register={report.plan.counts.get('register', 0)}  "
        f"merge_scope={report.plan.counts.get('merge_scope', 0)}  "
        f"already_registered={report.plan.counts.get('already_registered', 0)}  "
        f"conflict={report.plan.counts.get('conflict', 0)}  "
        f"skip={report.plan.counts.get('skip', 0)}",
    ]
    if report.backup_path:
        lines.append(f"  backup: {report.backup_path}")
    if not report.dry_run:
        lines.append(f"  applied={report.applied}  merged={report.merged}  unchanged={report.unchanged}")
    for c in report.conflicts:
        lines.append(f"  CONFLICT   {c['relative_path']}  ({c['reason']})")
    return "\n".join(lines)


def dump_report_json(report: MigrationReport) -> str:
    return json.dumps(report.to_dict(), indent=2, ensure_ascii=False)
